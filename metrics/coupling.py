#!/usr/bin/env python3
"""Mede acoplamento dos módulos de app/helpdesk segundo a régua do desafio.

Componente = cada .py sob a raiz, exceto __init__.py, identificado pelo caminho
com pontos. Dependência = import (relativo ou absoluto) que resolve para outro
componente. Bibliotecas externas e da biblioteca padrão não contam.

Ca = quantos componentes importam este componente.
Ce = quantos componentes este componente importa.
I  = Ce / (Ce + Ca), ou 0 quando Ce + Ca == 0.
A  = classes abstratas (herdam de typing.Protocol ou abc.ABC) / total de classes.
D  = |A + I - 1|.

Saídas:
  metrics/results/<name>.csv  com cabeçalho component,ca,ce,i,a,d
  metrics/results/<name>.png  com o gráfico A x I e a Main Sequence
"""

from __future__ import annotations

import argparse
import ast
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402


ABSTRACT_BASES = {"Protocol", "ABC"}


def module_parts(root: Path, path: Path) -> tuple[str, ...]:
    return path.relative_to(root).with_suffix("").parts


def component_name(root: Path, path: Path) -> str:
    return ".".join(module_parts(root, path))


def discover(root: Path) -> dict[str, Path]:
    components = {}
    for path in sorted(root.rglob("*.py")):
        if path.name == "__init__.py":
            continue
        components[component_name(root, path)] = path
    return components


def _absolute_target(module: str | None) -> str | None:
    """Converte um módulo absoluto do pacote helpdesk para o nome do componente."""
    if not module:
        return None
    module = module.strip(".")
    prefix = "helpdesk."
    if module.startswith(prefix):
        return module[len(prefix):]
    if module == "helpdesk":
        return None
    return module


def _relative_base(component: str, level: int, module: str | None) -> str:
    """Resolve `from ...module import x` para o prefixo absoluto dentro de helpdesk."""
    package_parts = component.split(".")[:-1]
    if level > 1:
        package_parts = package_parts[: max(0, len(package_parts) - (level - 1))]
    parts = list(package_parts)
    if module:
        parts.extend(module.split("."))
    return ".".join(parts)


def _candidate(prefix: str, alias: str) -> str:
    return f"{prefix}.{alias}" if prefix else alias


def dependencies(component: str, tree: ast.AST, components: set[str]) -> set[str]:
    found: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = _absolute_target(alias.name)
                if target in components:
                    found.add(target)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = _relative_base(component, node.level, node.module)
            else:
                base = _absolute_target(node.module) or ""

            # `from .schemas import Foo` depende do componente schemas, não de
            # um hipotético `schemas.Foo`.
            if base in components:
                found.add(base)

            for alias in node.names:
                if alias.name == "*":
                    continue
                candidate = _candidate(base, alias.name)
                if candidate in components:
                    found.add(candidate)
                elif base in components:
                    found.add(base)

    found.discard(component)
    return found


def class_counts(tree: ast.AST) -> tuple[int, int]:
    total = 0
    abstract = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        total += 1
        for base in node.bases:
            if isinstance(base, ast.Name) and base.id in ABSTRACT_BASES:
                abstract += 1
                break
            if (
                isinstance(base, ast.Attribute)
                and isinstance(base.value, ast.Name)
                and base.value.id in {"typing", "abc"}
                and base.attr in ABSTRACT_BASES
            ):
                abstract += 1
                break
    return abstract, total


def measure(root: Path) -> list[dict]:
    components = discover(root)
    component_names = set(components)
    parsed: dict[str, ast.AST] = {}
    incoming: dict[str, set[str]] = defaultdict(set)
    outgoing: dict[str, set[str]] = {}

    for name, path in components.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        parsed[name] = tree
        deps = dependencies(name, tree, component_names)
        outgoing[name] = deps
        for dep in deps:
            incoming[dep].add(name)

    rows = []
    for name in sorted(components):
        ca = len(incoming[name])
        ce = len(outgoing[name])
        i = ce / (ce + ca) if (ce + ca) else 0.0
        abstract, total = class_counts(parsed[name])
        a = abstract / total if total else 0.0
        d = abs(a + i - 1)
        rows.append(
            {
                "component": name,
                "ca": ca,
                "ce": ce,
                "i": round(i, 2),
                "a": round(a, 2),
                "d": round(d, 2),
            }
        )
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["component", "ca", "ce", "i", "a", "d"]
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "component": row["component"],
                    "ca": row["ca"],
                    "ce": row["ce"],
                    "i": f"{row['i']:.2f}",
                    "a": f"{row['a']:.2f}",
                    "d": f"{row['d']:.2f}",
                }
            )


def write_plot(rows: list[dict], path: Path, title: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(12, 7))

    # Main Sequence: A + I = 1.
    ax.plot([0, 1], [1, 0], color="#1f4e79", linewidth=2, label="Main Sequence (A + I = 1)")
    # Zona de dor: A < 0.5, I < 0.5 e D >= 0.5 => A + I <= 0.5.
    ax.fill([0, 0.5, 0, 0], [0, 0, 0.5, 0], color="#f4b6b6", alpha=0.55, label="Zona de dor")

    index_by_component = {
        row["component"]: index for index, row in enumerate(rows, start=1)
    }
    handles = []
    for index, row in enumerate(rows, start=1):
        pain = row["a"] < 0.5 and row["i"] < 0.5 and row["d"] >= 0.5
        color = "#c00000" if pain else "#2e7d32"
        handles.append(
            Line2D(
                [0],
                [0],
                marker="o",
                color="none",
                markerfacecolor=color,
                markeredgecolor="black",
                markersize=8,
                label=f"{index}. {row['component']}",
            )
        )

    groups: dict[tuple[float, float], list[dict]] = {}
    for row in rows:
        groups.setdefault((row["i"], row["a"]), []).append(row)

    for (i_value, a_value), group in sorted(groups.items()):
        pain = any(
            row["a"] < 0.5 and row["i"] < 0.5 and row["d"] >= 0.5
            for row in group
        )
        color = "#c00000" if pain else "#2e7d32"
        ax.scatter(
            i_value,
            a_value,
            s=130,
            color=color,
            edgecolors="black",
            linewidths=0.7,
            zorder=3,
        )
        labels = ",".join(
            str(index_by_component[row["component"]]) for row in group
        )
        ax.annotate(
            labels,
            (i_value, a_value),
            textcoords="offset points",
            xytext=(0, 10),
            fontsize=8,
            ha="center",
            va="bottom",
            fontweight="bold",
            zorder=4,
        )

    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("I = instabilidade (Ce / (Ce + Ca))")
    ax.set_ylabel("A = abstração")
    ax.set_title(
        f"{title} — A × I\n"
        "números = componentes da legenda; vermelho = zona de dor; verde = fora"
    )
    ax.grid(True, linestyle=":", linewidth=0.6, alpha=0.6)

    first_legend = ax.legend(loc="upper left", fontsize=8)
    ax.add_artist(first_legend)
    ax.legend(
        handles=handles,
        loc="center left",
        bbox_to_anchor=(1.02, 0.5),
        fontsize=8,
        frameon=True,
        title="Componentes",
    )
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "code_path",
        nargs="?",
        default=str(repo_root / "app" / "helpdesk"),
        help="pasta app/helpdesk de qualquer checkout",
    )
    parser.add_argument("--name", required=True, help="nome de saída (ex.: v1-coupled)")
    parser.add_argument(
        "--out-dir",
        default=str(repo_root / "metrics" / "results"),
        help="diretório de saída",
    )
    args = parser.parse_args()

    root = Path(args.code_path).resolve()
    if not root.is_dir():
        raise SystemExit(f"pasta não encontrada: {root}")

    rows = measure(root)
    out_dir = Path(args.out_dir)
    csv_path = out_dir / f"{args.name}.csv"
    png_path = out_dir / f"{args.name}.png"
    write_csv(rows, csv_path)
    write_plot(rows, png_path, args.name)

    print(f"component,ca,ce,i,a,d")
    for row in rows:
        print(
            f"{row['component']},{row['ca']},{row['ce']},"
            f"{row['i']:.2f},{row['a']:.2f},{row['d']:.2f}"
        )
    print(f"\nCSV: {csv_path}")
    print(f"PNG: {png_path}")


if __name__ == "__main__":
    main()
