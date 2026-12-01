"""Camada de análise plugável.

Todo analisador recebe o Raio-X (dict já agregado) + as transações cruas e devolve uma lista
de insights `{key, tone, title, text}` (tone: info | good | warn).

- `RulesAnalyzer`  → determinístico, sempre ligado.
- `LLMAnalyzer`    → ponto de encaixe para IA (ainda não implementado).

Para plugar uma API externa: implemente `Analyzer`, registre em `REGISTRY`.
"""
from __future__ import annotations

import os
from collections import Counter
from typing import Protocol

from .analytics import brl, month_label, add_months, pct


class NotConfigured(RuntimeError):
    pass


class Analyzer(Protocol):
    name: str
    label: str

    def available(self) -> tuple[bool, str]: ...
    def analyze(self, xray: dict, rows: list[dict]) -> list[dict]: ...


def _insight(key: str, tone: str, title: str, text: str) -> dict:
    return {"key": key, "tone": tone, "title": title, "text": text}


class RulesAnalyzer:
    name = "regras"
    label = "Regras determinísticas"

    def available(self) -> tuple[bool, str]:
        return True, "Sempre ativo — sem custo, sem enviar dados para fora."

    def analyze(self, xray: dict, rows: list[dict]) -> list[dict]:
        k = xray["kpis"]
        inst = xray["installments"]
        st = xray["statement"]
        out: list[dict] = []

        # 1. peso do parcelado, separando compras novas (parcela 1) das anteriores
        tone = "warn" if k["parcelado_share"] >= 35 else "info"
        parcelas = [r for r in rows if r["kind"] == "parcela"]
        novas = [r for r in parcelas if r["inst_number"] == 1]
        total_novas = sum(r["amount_cents"] for r in novas)
        out.append(_insight(
            "parcelado_share", tone, f"{k['parcelado_share']:.0f}% da fatura são parcelas",
            f"{brl(k['parcelado'])} de {brl(k['total'])}. Desse valor, {brl(k['parcelado'] - total_novas)} "
            f"vêm de parcelamentos que já estavam em andamento ({len(parcelas) - len(novas)}) e "
            f"{brl(total_novas)} são primeiras parcelas ({len(novas)}), de compras que entraram agora.",
        ))

        # 2. próximo mês já comprometido
        if inst["projection"]:
            nxt = inst["projection"][0]
            out.append(_insight(
                "next_month", "warn", f"{month_label(nxt['month'])} já nasce com {brl(nxt['total'])}",
                f"São {nxt['count']} parcelas contratadas — equivale a {pct(nxt['total'], k['total']):.0f}% "
                f"da fatura atual, antes de qualquer compra nova. Total ainda a pagar em parcelas futuras: "
                f"{brl(inst['remaining_total'])}.",
            ))

        # 3. folga que se abre
        if inst["ending_now"]["count"]:
            e = inst["ending_now"]
            out.append(_insight(
                "ending", "good", f"{brl(e['total'])} saem da fatura no próximo ciclo",
                f"{e['count']} parcelamentos pagam a última parcela agora. É folga real — "
                f"se não for reocupada por novas compras parceladas.",
            ))

        # 4. estabelecimento mais frequente (à vista)
        avista = [r for r in rows if r["kind"] == "avista"]
        if avista:
            freq = Counter(r["merchant"] for r in avista)
            merchant, n = freq.most_common(1)[0]
            tot = sum(r["amount_cents"] for r in avista if r["merchant"] == merchant)
            out.append(_insight(
                "frequent", "info", f"{merchant}: {n} compras no ciclo",
                f"{brl(tot)} no total (ticket médio {brl(round(tot / n))}), "
                f"{pct(tot, k['avista']):.0f}% do gasto à vista. Gastos pequenos e recorrentes "
                f"costumam passar despercebidos — bom candidato a uma meta mensal.",
            ))

        # 5. comida fora de casa
        food = [c for c in xray["by_category"] if c["name"] in ("Alimentação", "Padaria & Doces")]
        if food:
            ft = sum(c["avista"] for c in food)
            out.append(_insight(
                "food", "info", f"Alimentação fora + padaria: {brl(ft)}",
                f"{pct(ft, k['avista']):.0f}% de tudo que foi gasto à vista. "
                f"Mercado, separado, soma {brl(next((c['avista'] for c in xray['by_category'] if c['name'] == 'Mercado'), 0))}.",
            ))

        # 6. combustível
        fuel = [r for r in avista if r["category"] == "Combustível"]
        if fuel:
            ft = sum(r["amount_cents"] for r in fuel)
            out.append(_insight(
                "fuel", "info", f"Combustível: {len(fuel)} abastecimentos",
                f"{brl(ft)} no ciclo (média {brl(round(ft / len(fuel)))} por parada).",
            ))

        # 7. concentração
        top5 = sum(m["total"] for m in xray["top_merchants"][:5])
        out.append(_insight(
            "concentration", "info", f"5 estabelecimentos = {pct(top5, k['total']):.0f}% da fatura",
            "Poucos nomes concentram o gasto — é onde negociação, limite por categoria ou troca de hábito rende mais.",
        ))

        # 8. higiene dos dados
        rv = xray["review"]
        if rv["count"]:
            out.append(_insight(
                "review", "warn", f"{rv['count']} lançamentos com categoria a confirmar",
                f"Somam {brl(rv['total'])}. Corrija na aba Transações — o app aprende e aplica ao "
                f"mesmo estabelecimento nas próximas faturas.",
            ))
        return out


class LLMAnalyzer:
    """Stub para IA. Implementar `analyze` chamando o provedor escolhido.

    Sugestão: enviar apenas o Raio-X agregado (sem descrições cruas) e pedir um JSON no
    formato de insight. Chave via variável de ambiente.
    """

    name = "llm"
    label = "Análise por IA (LLM)"

    def available(self) -> tuple[bool, str]:
        if not os.getenv("ANTHROPIC_API_KEY"):
            return False, "Defina ANTHROPIC_API_KEY e implemente analyze() neste módulo."
        return False, "Chave encontrada, mas o analisador ainda não foi implementado."

    def analyze(self, xray: dict, rows: list[dict]) -> list[dict]:
        raise NotConfigured(self.available()[1])


REGISTRY: dict[str, Analyzer] = {a.name: a for a in (RulesAnalyzer(), LLMAnalyzer())}


def run_builtin_insights(xray: dict, rows: list[dict]) -> list[dict]:
    return REGISTRY["regras"].analyze(xray, rows)
