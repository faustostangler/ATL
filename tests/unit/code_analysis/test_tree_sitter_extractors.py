"""Unit tests for multi-language `tree-sitter` extractors (SPEC-0010).

Covers `TypeScriptJsExtractor`, `GoExtractor`, `RustExtractor`, and
`default_language_extractors()`.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

from atl.code_analysis.infrastructure.tree_sitter_extractor import (
    GoExtractor,
    RustExtractor,
    TypeScriptJsExtractor,
    default_language_extractors,
)
from atl.contracts.atlas_types import ZonePolicy


def test_default_language_extractors_covers_all_supported_extensions() -> None:
    """Verify `default_language_extractors` returns Python, TS/JS, Go, and Rust."""
    extractors = default_language_extractors()
    assert [ext.language_name for ext in extractors] == [
        "python",
        "typescript",
        "go",
        "rust",
    ]
    all_extensions: set[str] = set()
    for ext in extractors:
        all_extensions.update(ext.supported_extensions)
    assert all_extensions == {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".go",
        ".rs",
    }


class TestTypeScriptJsExtractor:
    """Deep feature tests for `TypeScriptJsExtractor`."""

    def test_extracts_ts_symbols_imports_metrics_and_exports(self) -> None:
        """Extracts classes, interfaces, enums, aliases, async methods, CC, and imports."""
        source = textwrap.dedent(
            """\
            /** Billing module handling invoices. */
            import { formatCurrency } from "./helper";
            import React from "react";
            const fs = require("node:fs");
            const localCfg = require("../config/default");

            export type InvoiceId = string;

            export const MAX_RETRIES = 3;

            export enum InvoiceStatus {
              Draft = "draft",
              Paid = "paid",
            }

            /** Contract for payment processors. */
            export interface PaymentGateway {
              charge(amount: number): Promise<boolean>;
            }

            /** Aggregate representing an invoice. */
            export class Invoice {
              readonly id: InvoiceId;
              private total: number = 0;

              /** Compute invoice total with guard checks. */
              async compute(items: number[]): Promise<number> {
                // Reject empty invoice inputs.
                if (items.length === 0) {
                  throw new Error("empty invoice");
                }
                let sum = 0;
                for (const item of items) {
                  if (item > 0 && item < 1000) {
                    sum += item;
                  }
                }
                return formatCurrency(sum);
              }
            }

            export const helperArrow = async (value: number): Promise<number> => {
              return value > 0 ? value : 0;
            };

            export function standalone(flag: boolean): string {
              return flag ? "yes" : "no";
            }
            """
        )
        extractor = TypeScriptJsExtractor()
        policy = ZonePolicy.default_hexagonal(".")
        snapshot = extractor.extract_module(
            repo_path="services/billing/domain/invoice.ts",
            source=source,
            src_root=".",
            root_pkg=".",
            zone_policy=policy,
        )

        assert snapshot is not None
        assert snapshot.context == "services"
        assert snapshot.layer
        assert "./helper" in snapshot.internal_imports
        assert "../config/default" in snapshot.internal_imports
        assert "react" in snapshot.external_imports
        assert "node:fs" in snapshot.external_imports

        cls_map = {cls.name: cls for cls in snapshot.classes}
        assert "InvoiceStatus" in cls_map
        assert cls_map["InvoiceStatus"].is_enum
        assert cls_map["InvoiceStatus"].kind == "enum"
        assert "PaymentGateway" in cls_map
        assert cls_map["PaymentGateway"].is_protocol
        assert cls_map["PaymentGateway"].kind == "protocol"
        assert "Invoice" in cls_map
        invoice = cls_map["Invoice"]
        assert invoice.doc.summary == "Aggregate representing an invoice."
        assert invoice.end_lineno > invoice.lineno
        assert invoice.ast_fingerprint
        compute = next(m for m in invoice.methods if m.name == "compute")
        assert compute.is_async
        assert compute.is_method
        assert compute.complexity > 1
        assert compute.doc.summary == "Compute invoice total with guard checks."
        assert any("formatCurrency" in call for call in compute.calls)
        assert compute.raises
        assert "Reject empty invoice inputs." in compute.comments

        fn_map = {fn.name: fn for fn in snapshot.functions}
        assert "helperArrow" in fn_map
        assert fn_map["helperArrow"].is_async
        assert fn_map["helperArrow"].complexity > 1
        assert "standalone" in fn_map
        assert fn_map["standalone"].complexity > 1

        assert any(alias.name == "InvoiceId" for alias in snapshot.type_aliases)
        assert any(const.name == "MAX_RETRIES" for const in snapshot.constants)
        assert "Invoice" in snapshot.re_exports
        assert "standalone" in snapshot.re_exports

    def test_extracts_tsx_component_and_empty_source_returns_none(self) -> None:
        """Handles TSX JSX syntax cleanly and returns `None` for empty input."""
        source = textwrap.dedent(
            """\
            import React from "react";

            export function Badge({ label }: { label: string }): JSX.Element {
              return <span className="badge">{label}</span>;
            }
            """
        )
        extractor = TypeScriptJsExtractor()
        snapshot = extractor.extract_module(
            repo_path="pages/Badge.tsx",
            source=source,
            src_root=".",
            root_pkg=".",
            zone_policy=ZonePolicy.default_hexagonal("."),
        )
        assert snapshot is not None
        assert any(fn.name == "Badge" for fn in snapshot.functions)
        assert (
            extractor.extract_module(
                repo_path="pages/empty.ts",
                source="   \n",
                src_root=".",
                root_pkg=".",
                zone_policy=ZonePolicy.default_hexagonal("."),
            )
            is None
        )

    def test_discovers_jest_vitest_mocha_tests(self) -> None:
        """Discovers `it`/`test`/`describe` test names inside test files."""
        source = textwrap.dedent(
            """\
            import { compute } from "./invoice";

            describe("Invoice", () => {
              it("computes total", () => {
                expect(compute([10])).toBe(10);
              });
              test("rejects empty", () => {
                expect(() => compute([])).toThrow();
              });
            });
            """
        )
        extractor = TypeScriptJsExtractor()
        info = extractor.extract_test_module(
            repo_path="services/billing/__tests__/invoice.test.ts",
            source=source,
            root_pkg=".",
        )
        assert info is not None
        assert "computes total" in info.test_names
        assert "rejects empty" in info.test_names
        assert "./invoice" in info.imported_modules

        non_test = extractor.extract_test_module(
            repo_path="services/billing/invoice.ts",
            source="export const x = 1;\n",
            root_pkg=".",
        )
        assert non_test is None

    def test_unwraps_arrow_iife_and_computes_real_complexity(self) -> None:
        """Unwraps top-level arrow IIFE so inner declarations report real McCabe CC."""
        source = textwrap.dedent(
            """\
            (() => {
              function init(a) {
                if (a) {
                  return 1;
                }
                return 2;
              }
              const run = (a, b) => {
                return a && b ? 1 : 0;
              };
            })();
            """
        )
        extractor = TypeScriptJsExtractor()
        snapshot = extractor.extract_module(
            repo_path="src/app/iife_arrow.js",
            source=source,
            src_root=".",
            root_pkg=".",
            zone_policy=ZonePolicy.default_hexagonal("."),
        )

        assert snapshot is not None
        fn_map = {fn.name: fn for fn in snapshot.functions}
        assert "init" in fn_map
        assert "run" in fn_map
        assert fn_map["init"].complexity == 2
        assert fn_map["run"].complexity == 3

    def test_unwraps_classic_iife_matching_atlas_js_pattern(self) -> None:
        """Unwraps top-level classic function-expression IIFE with strict mode directive."""
        source = textwrap.dedent(
            """\
            (function () {
              "use strict";
              function parse(x) {
                if (x) {
                  return 1;
                }
                return 0;
              }
            })();
            """
        )
        extractor = TypeScriptJsExtractor()
        snapshot = extractor.extract_module(
            repo_path="src/app/iife_classic.js",
            source=source,
            src_root=".",
            root_pkg=".",
            zone_policy=ZonePolicy.default_hexagonal("."),
        )

        assert snapshot is not None
        fn_map = {fn.name: fn for fn in snapshot.functions}
        assert "parse" in fn_map
        assert fn_map["parse"].complexity == 2

    def test_sets_is_generated_flag_by_repo_path(self) -> None:
        """Tags web_assets JS as generated while keeping regular app TS authored."""
        extractor = TypeScriptJsExtractor()
        policy = ZonePolicy.default_hexagonal(".")
        asset_snap = extractor.extract_module(
            repo_path="src/atl/publishing/infrastructure/web_assets/atlas.js",
            source="function ok() { return 1; }\n",
            src_root=".",
            root_pkg=".",
            zone_policy=policy,
        )
        authored_snap = extractor.extract_module(
            repo_path="src/app/index.ts",
            source="export function ok(): number { return 1; }\n",
            src_root=".",
            root_pkg=".",
            zone_policy=policy,
        )

        assert asset_snap is not None
        assert authored_snap is not None
        assert asset_snap.is_generated is True
        assert authored_snap.is_generated is False

    def test_extracts_real_atlas_js_iife_functions_and_complexity(self) -> None:
        """Parses repository atlas.js confirming IIFE unwrap yields real functions and CC."""
        repo_root = Path(__file__).resolve().parents[3]
        atlas_js_path = repo_root / "src/atl/publishing/infrastructure/web_assets/atlas.js"
        source = atlas_js_path.read_text(encoding="utf-8")

        extractor = TypeScriptJsExtractor()
        snapshot = extractor.extract_module(
            repo_path="src/atl/publishing/infrastructure/web_assets/atlas.js",
            source=source,
            src_root="src",
            root_pkg="atl",
            zone_policy=ZonePolicy.default_hexagonal("atl"),
        )

        assert snapshot is not None
        assert snapshot.is_generated is True
        assert len(snapshot.functions) >= 30
        assert sum(fn.complexity for fn in snapshot.functions) > 50


class TestGoExtractor:
    """Deep feature tests for `GoExtractor`."""

    def test_extracts_go_structs_interfaces_methods_funcs_and_imports(self) -> None:
        """Extracts structs, interfaces, receiver methods, comments, CC, and imports."""
        source = textwrap.dedent(
            """\
            // Package server handles HTTP endpoints.
            package server

            import (
                "fmt"
                "net/http"
                "example.com/app/internal/store"
            )

            // DefaultPort defines the default listening port.
            const DefaultPort = 8080

            // HandlerID identifies a registered handler.
            type HandlerID = string

            // Reader defines read behavior.
            type Reader interface {
                Read(key string) (string, error)
            }

            // Server holds HTTP server configuration.
            type Server struct {
                Addr string
                Port int
            }

            // Handle processes incoming requests.
            func (s *Server) Handle(w http.ResponseWriter, r *http.Request) error {
                // Reject empty path.
                if r.URL.Path == "" {
                    panic("empty path")
                }
                for i := 0; i < 3; i++ {
                    fmt.Println(i)
                }
                return nil
            }

            // NewServer creates a Server instance.
            func NewServer(addr string) *Server {
                return &Server{Addr: addr, Port: DefaultPort}
            }
            """
        )
        extractor = GoExtractor()
        snapshot = extractor.extract_module(
            repo_path="cmd/server/main.go",
            source=source,
            src_root=".",
            root_pkg=".",
            zone_policy=ZonePolicy.default_hexagonal("."),
        )

        assert snapshot is not None
        assert snapshot.context == "cmd"
        assert "fmt" in snapshot.external_imports
        assert "net/http" in snapshot.external_imports
        assert "example.com/app/internal/store" in snapshot.external_imports

        cls_map = {cls.name: cls for cls in snapshot.classes}
        assert "Reader" in cls_map
        assert cls_map["Reader"].is_protocol
        assert cls_map["Reader"].kind == "protocol"
        assert "Server" in cls_map
        server = cls_map["Server"]
        assert server.doc.summary == "Server holds HTTP server configuration."
        assert len(server.fields) >= 2
        handle = next(m for m in server.methods if m.name == "Handle")
        assert handle.is_method
        assert handle.complexity > 1
        assert handle.doc.summary == "Handle processes incoming requests."
        assert any("Println" in call for call in handle.calls)
        assert handle.raises

        assert any(fn.name == "NewServer" for fn in snapshot.functions)
        assert any(const.name == "DefaultPort" for const in snapshot.constants)
        assert any(alias.name == "HandlerID" for alias in snapshot.type_aliases)

    def test_discovers_go_test_functions(self) -> None:
        """Discovers `Test*`, `Benchmark*`, and `Fuzz*` in `*_test.go` files."""
        source = textwrap.dedent(
            """\
            package server

            import "testing"

            func TestHandle(t *testing.T) {}
            func BenchmarkHandle(b *testing.B) {}
            func helperNotATest() {}
            """
        )
        extractor = GoExtractor()
        info = extractor.extract_test_module(
            repo_path="cmd/server/main_test.go",
            source=source,
            root_pkg=".",
        )
        assert info is not None
        assert info.test_names == ("BenchmarkHandle", "TestHandle")


class TestRustExtractor:
    """Deep feature tests for `RustExtractor`."""

    def test_extracts_rust_structs_traits_enums_impl_methods_and_imports(self) -> None:
        """Extracts structs, traits, enums, impl methods, doc comments, CC, and imports."""
        source = textwrap.dedent(
            """\
            //! Domain module for user accounts.

            use crate::domain::user::User;
            use super::errors::DomainError;
            use serde::Serialize;

            /// Maximum login retry count.
            pub const MAX_ATTEMPTS: usize = 5;

            /// Type alias for user identifier.
            pub type UserId = u64;

            /// Account lifecycle states.
            pub enum AccountState {
                Active,
                Suspended,
            }

            /// Persistence port for accounts.
            pub trait AccountRepo {
                fn find(&self, id: UserId) -> Option<Account>;
            }

            /// Account aggregate.
            pub struct Account {
                pub id: UserId,
                pub state: AccountState,
            }

            impl Account {
                /// Validate account state transition.
                pub async fn activate(&mut self, flag: bool) -> Result<(), DomainError> {
                    // Reject invalid state transition.
                    if !flag {
                        panic!("cannot activate");
                    }
                    match self.state {
                        AccountState::Active => Ok(()),
                        AccountState::Suspended => {
                            self.state = AccountState::Active;
                            notify(self.id);
                            Ok(())
                        }
                    }
                }
            }

            /// Create a default account.
            pub fn build_account(id: UserId) -> Account {
                Account { id, state: AccountState::Active }
            }
            """
        )
        extractor = RustExtractor()
        snapshot = extractor.extract_module(
            repo_path="crates/core/account.rs",
            source=source,
            src_root=".",
            root_pkg=".",
            zone_policy=ZonePolicy.default_hexagonal("."),
        )

        assert snapshot is not None
        assert snapshot.context == "crates"
        assert "crate::domain::user::User" in snapshot.internal_imports
        assert "super::errors::DomainError" in snapshot.internal_imports
        assert "serde::Serialize" in snapshot.external_imports

        cls_map = {cls.name: cls for cls in snapshot.classes}
        assert "AccountState" in cls_map
        assert cls_map["AccountState"].is_enum
        assert cls_map["AccountState"].kind == "enum"
        assert "AccountRepo" in cls_map
        assert cls_map["AccountRepo"].is_protocol
        assert cls_map["AccountRepo"].kind == "protocol"
        assert "Account" in cls_map
        account = cls_map["Account"]
        assert account.doc.summary == "Account aggregate."
        activate = next(m for m in account.methods if m.name == "activate")
        assert activate.is_async
        assert activate.is_method
        assert activate.complexity > 1
        assert activate.doc.summary == "Validate account state transition."
        assert any("notify" in call for call in activate.calls)
        assert activate.raises

        assert any(fn.name == "build_account" for fn in snapshot.functions)
        assert any(const.name == "MAX_ATTEMPTS" for const in snapshot.constants)
        assert any(alias.name == "UserId" for alias in snapshot.type_aliases)

    def test_discovers_rust_test_functions(self) -> None:
        """Discovers `#[test]` and `#[tokio::test]` functions in Rust modules."""
        source = textwrap.dedent(
            """\
            #[cfg(test)]
            mod tests {
                #[test]
                fn parses_valid_input() {
                    assert_eq!(1, 1);
                }

                #[tokio::test]
                async fn handles_async_flow() {
                    assert!(true);
                }

                fn helper() {}
            }
            """
        )
        extractor = RustExtractor()
        info = extractor.extract_test_module(
            repo_path="crates/core/account.rs",
            source=source,
            root_pkg=".",
        )
        assert info is not None
        assert info.test_names == ("handles_async_flow", "parses_valid_input")
