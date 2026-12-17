"""Adaptadores dos provedores (Gemini e Claude): mesma entrada, mesma saída.

Ninguém chama isto diretamente: tudo passa por `app.ai.client.generate`, que registra o uso.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any

import anthropic
import httpx2
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from .config import Resolved
from .errors import AiUnavailable, bad_response, from_status, network

TIMEOUT_S = 120
CHECK_TIMEOUT_S = 20


@dataclass(frozen=True)
class Attachment:
    """Arquivo enviado junto (imagem ou PDF)."""

    mime: str
    data: bytes


Part = str | Attachment


@dataclass
class Reply:
    parsed: BaseModel | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    # rodada com ferramentas (assistente): texto final ou pedidos de ferramenta
    text: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw_assistant: Any = None


# ---------- Gemini ----------


def _gemini_parts(parts: list[Part]) -> list[Any]:
    return [types.Part.from_bytes(data=p.data, mime_type=p.mime) if isinstance(p, Attachment) else p for p in parts]


async def _google(resolved: Resolved, system: str, parts: list[Part], schema: type[BaseModel]) -> Reply:
    client = genai.Client(api_key=resolved.key, http_options=types.HttpOptions(timeout=TIMEOUT_S * 1000))
    config = types.GenerateContentConfig(
        system_instruction=system, response_mime_type="application/json", response_schema=schema,
        thinking_config=types.ThinkingConfig(thinking_level="LOW"),
    )
    try:
        response = await client.aio.models.generate_content(model=resolved.model, contents=_gemini_parts(parts), config=config)
    except genai_errors.APIError as error:
        raise from_status("google", getattr(error, "code", None), resolved.model) from None
    except httpx2.HTTPError:
        raise network("google") from None
    finally:
        await client.aio.aclose()
    meta = response.usage_metadata
    reply = Reply(input_tokens=getattr(meta, "prompt_token_count", None) or 0,
                  output_tokens=(getattr(meta, "candidates_token_count", None) or 0) + (getattr(meta, "thoughts_token_count", None) or 0))
    try:
        reply.parsed = schema.model_validate_json(response.text or "")
    except ValidationError:
        raise bad_response() from None
    return reply


async def _google_tools(resolved: Resolved, system: str, history: list[Any], tools: list[dict[str, Any]]) -> Reply:
    client = genai.Client(api_key=resolved.key, http_options=types.HttpOptions(timeout=TIMEOUT_S * 1000))
    declarations = [types.FunctionDeclaration(name=t["name"], description=t["description"], parameters_json_schema=t["input_schema"])
                    for t in tools]
    config = types.GenerateContentConfig(
        system_instruction=system, tools=[types.Tool(function_declarations=declarations)],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        thinking_config=types.ThinkingConfig(thinking_level="LOW"),
    )
    try:
        response = await client.aio.models.generate_content(model=resolved.model, contents=history, config=config)
    except genai_errors.APIError as error:
        raise from_status("google", getattr(error, "code", None), resolved.model) from None
    except httpx2.HTTPError:
        raise network("google") from None
    finally:
        await client.aio.aclose()
    meta = response.usage_metadata
    reply = Reply(input_tokens=getattr(meta, "prompt_token_count", None) or 0,
                  output_tokens=(getattr(meta, "candidates_token_count", None) or 0) + (getattr(meta, "thoughts_token_count", None) or 0))
    content = response.candidates[0].content if response.candidates else None
    if content is None:
        raise bad_response()
    reply.raw_assistant = content
    for i, part in enumerate(content.parts or []):
        if part.function_call:
            call = part.function_call
            reply.tool_calls.append({"id": call.id or f"call-{i}", "name": call.name, "input": dict(call.args or {}), "native_id": call.id})
        elif part.text and not part.thought:
            reply.text += part.text
    return reply


# ---------- Claude ----------


def _claude_content(parts: list[Part]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for p in parts:
        if isinstance(p, Attachment):
            kind = "document" if p.mime == "application/pdf" else "image"
            blocks.append({"type": kind, "source": {"type": "base64", "media_type": p.mime, "data": base64.standard_b64encode(p.data).decode()}})
        else:
            blocks.append({"type": "text", "text": p})
    return blocks


def _claude_error(error: Exception, model: str) -> AiUnavailable:
    if isinstance(error, anthropic.APIStatusError):
        return from_status("anthropic", error.status_code, model)
    return network("anthropic")


async def _anthropic(resolved: Resolved, system: str, parts: list[Part], schema: type[BaseModel]) -> Reply:
    client = anthropic.AsyncAnthropic(api_key=resolved.key, timeout=TIMEOUT_S, max_retries=1)
    try:
        response = await client.messages.parse(
            model=resolved.model, max_tokens=16000, system=system,
            messages=[{"role": "user", "content": _claude_content(parts)}],
            output_format=schema, output_config={"effort": "low"},
        )
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
        raise _claude_error(error, resolved.model) from None
    finally:
        await client.close()
    reply = Reply(input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens)
    if response.stop_reason == "refusal":
        raise AiUnavailable("refused", "O Claude recusou este pedido. Reformule ou envie outro conteúdo.")
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise bad_response()
    reply.parsed = response.parsed_output
    return reply


async def _anthropic_tools(resolved: Resolved, system: str, history: list[Any], tools: list[dict[str, Any]]) -> Reply:
    client = anthropic.AsyncAnthropic(api_key=resolved.key, timeout=TIMEOUT_S, max_retries=1)
    try:
        response = await client.messages.create(
            model=resolved.model, max_tokens=16000, system=system, messages=history,
            tools=tools, output_config={"effort": "low"},
        )
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
        raise _claude_error(error, resolved.model) from None
    finally:
        await client.close()
    if response.stop_reason == "refusal":
        raise AiUnavailable("refused", "O Claude recusou este pedido. Reformule a pergunta.")
    reply = Reply(input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens, raw_assistant=response.content)
    for block in response.content:
        if block.type == "tool_use":
            reply.tool_calls.append({"id": block.id, "name": block.name, "input": block.input if isinstance(block.input, dict) else json.loads(block.input)})
        elif block.type == "text":
            reply.text += block.text
    return reply


# ---------- histórico do assistente ----------


def start_history(provider: str, turns: list[tuple[str, str]]) -> list[Any]:
    """Conversa (papel, texto) no formato do provedor. Papéis: "user" e "assistant"."""
    if provider == "google":
        return [types.Content(role="model" if role == "assistant" else "user", parts=[types.Part.from_text(text=text)]) for role, text in turns]
    return [{"role": role, "content": text} for role, text in turns]


def add_tool_results(provider: str, history: list[Any], reply: Reply, results: list[dict[str, Any]]) -> None:
    """Acrescenta a rodada do modelo e as respostas das ferramentas (na mesma ordem dos pedidos)."""
    if provider == "google":
        history.append(reply.raw_assistant)
        history.append(types.Content(role="user", parts=[
            types.Part.from_function_response(name=call["name"], response={"result": result}, id=call.get("native_id"))
            for call, result in zip(reply.tool_calls, results)
        ]))
        return
    history.append({"role": "assistant", "content": reply.raw_assistant})
    history.append({"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": call["id"], "content": json.dumps(result, ensure_ascii=False, default=str)}
        for call, result in zip(reply.tool_calls, results)
    ]})


# ---------- entrada única ----------


async def structured(resolved: Resolved, system: str, parts: list[Part], schema: type[BaseModel]) -> Reply:
    fn = _google if resolved.provider == "google" else _anthropic
    return await fn(resolved, system, parts, schema)


async def tool_turn(resolved: Resolved, system: str, history: list[Any], tools: list[dict[str, Any]]) -> Reply:
    fn = _google_tools if resolved.provider == "google" else _anthropic_tools
    return await fn(resolved, system, history, tools)


async def check_key(provider: str, key: str, model: str) -> None:
    """Confirma a chave consultando o modelo, sem gerar texto (não gasta cota de geração). Levanta AiUnavailable."""
    if provider == "google":
        client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=CHECK_TIMEOUT_S * 1000))
        try:
            await client.aio.models.get(model=model)
        except genai_errors.APIError as error:
            raise from_status("google", getattr(error, "code", None), model) from None
        except httpx2.HTTPError:
            raise network("google") from None
        finally:
            await client.aio.aclose()
        return
    client = anthropic.AsyncAnthropic(api_key=key, timeout=CHECK_TIMEOUT_S, max_retries=0)
    try:
        await client.models.retrieve(model)
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
        raise _claude_error(error, model) from None
    finally:
        await client.close()
