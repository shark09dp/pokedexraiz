"""Falhas da IA com motivo e mensagem prontos para a tela.

A classificação é sempre pelo código HTTP devolvido pelo SDK, nunca pelo texto do erro (que também não é repassado).
"""

from __future__ import annotations

PROVIDER_NAME = {"google": "Gemini", "anthropic": "Claude"}


class AiUnavailable(Exception):
    def __init__(self, reason: str, message: str, code: int | None = None):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.code = code


def from_status(provider: str, code: int | None, model: str) -> AiUnavailable:
    name = PROVIDER_NAME.get(provider, provider)
    if code == 429:
        return AiUnavailable("quota", f"A cota da chave do {name} acabou por agora. Espere a renovação ou peça ao administrador.", code)
    if code in (401, 403) or (provider == "google" and code == 400):
        # o Google responde 400 para chave inválida
        return AiUnavailable("invalid_key", f"O {name} recusou a chave. Confira se ela foi copiada por inteiro e está ativa.", code)
    if code == 402:
        return AiUnavailable("billing", f"A conta do {name} está sem crédito. Fale com o administrador.", code)
    if code == 404:
        return AiUnavailable("model_unavailable", f"O modelo {model} não está disponível para esta chave.", code)
    if code == 413:
        return AiUnavailable("too_large", "O conteúdo enviado é grande demais. Envie um arquivo menor ou divida em partes.", code)
    if code == 400:
        return AiUnavailable("bad_request", f"O {name} não aceitou o conteúdo enviado (erro 400). Tente outro formato.", code)
    return AiUnavailable("unavailable", f"O {name} está indisponível no momento (erro {code}). Tente de novo em instantes.", code)


def network(provider: str) -> AiUnavailable:
    return AiUnavailable("network", f"Sem conexão com o {PROVIDER_NAME.get(provider, provider)}. Verifique a internet e tente de novo.")


def bad_response() -> AiUnavailable:
    return AiUnavailable("bad_response", "A IA devolveu uma resposta incompleta. Tente de novo.")
