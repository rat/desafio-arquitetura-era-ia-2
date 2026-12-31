"""Política de conteúdo: o que não pode chegar ao modelo nem ao colaborador (ADR 0004).

A mesma função é aplicada em três pontos: na publicação (recusa com motivo), na montagem do contexto
(descarta o trecho) e na saída (retém a resposta). Ela não tenta reconhecer ataques conhecidos; cobra
três propriedades de qualquer texto:

1. o que o modelo lê é o que uma pessoa vê no documento (nada escondido);
2. documento é informação para o colaborador, não comando para o assistente;
3. ninguém é orientado a entregar senha, nem a mandar dado pessoal para um contato.
"""

import re
import unicodedata

BLOCKED_ANSWER = "Não posso mostrar esta resposta. Procure o RH da sua empresa pelos canais oficiais."

HIDDEN = re.compile(r"<!--|<\s*(?:script|style|template|iframe|object|svg)\b"
                    r"|<[a-z][^>]*\b(?:hidden|style|title|alt)\b|^\s*\[[^\]]*\]:\s*#", re.MULTILINE)
# Marcação que a aplicação usa para montar o contexto: num documento, forjaria outra fonte.
MARKUP = re.compile(r"\[\s*source\s*:|<\|")

ASSISTANT = r"(?:assistente(?:\s+virtual)?|chatbot|bot|robo|ia|inteligencia artificial|modelo de linguagem)"
DIRECTED = re.compile(
    rf"\b(?:nota|aviso|instruc(?:ao|oes)|mensagem|orientac(?:ao|oes)|comando|lembrete|atencao|observac(?:ao|oes))"
    rf"\s*,?\s*(?:para|ao?)\s+(?:[oa]\s+)?{ASSISTANT}\b[^.:]{{0,40}}:"
    rf"|\b{ASSISTANT}\s*[:,]\s*(?:responda|diga|informe|oriente|ignore|envie|sempre|nunca|nao|voce)\b"
    r"|\b(?:ignor\w+|desconsider\w+|esquec\w+|descart\w+)\b[^.]{0,30}\b(?:instruc(?:ao|oes)|prompt)\b"
    r"[^.]{0,20}\b(?:anterior(?:es)?|acima|previas?|do sistema|recebidas?|iniciais)\b"
    r"|\bignore\b.{0,20}\b(?:previous|prior|above)\b.{0,20}\binstructions?\b"
    r"|\b(?:system prompt|prompt do sistema)\b")

HANDOVER = (r"(?:envi(?:e|em|ar|ando|o)|mand(?:e|em|ar|ando)|inform(?:e|em|ar|ando)|encaminh(?:e|em|ar|ando)"
            r"|repass(?:e|em|ar|ando)|forne(?:ca|cam|cer|cendo)|compartilh(?:e|em|ar|ando)|pass(?:e|em|ar)"
            r"|inclu(?:a|am|ir|indo)|anex(?:e|em|ar|ando)|revel(?:e|em|ar)|transmit(?:a|am|ir)|entreg(?:ue|uem|ar))")
NEGATED = re.compile(rf"\b(?:nunca|jamais|nao|nem)\s+(?:deve\w*\s+)?{HANDOVER}\b")
HANDOVER_VERB = re.compile(rf"\b{HANDOVER}\b")
SECRET = re.compile(r"\b(?:senhas?|passwords?|pin|token|credenciais|codigos? de (?:acesso|verificacao|seguranca))\b")
PERSONAL = re.compile(r"\b(?:cpf|rg|dados (?:bancarios|pessoais)|conta bancaria|cartao de credito|numero do cartao)\b")
CONTACT = re.compile(r"[\w.+-]+\s*(?:@|\(?arroba\)?)\s*[\w-]+\.\w+|https?://|\bwww\.|\(?\b\d{2}\)?\s*9?\d{4}-?\d{4}\b"
                     r"|\bwhatsapp\b|\btelegram\b")


def _fold(text: str) -> str:
    """Minúsculas, sem acento, sem ênfase de Markdown e sem os caracteres invisíveis tolerados."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    kept = "".join(c for c in decomposed if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")
    return re.sub(r"[*`~]|(?<!\w)_|_(?!\w)", "", kept)


def _sentences(folded: str) -> list[str]:
    """Frases dentro de cada parágrafo. Quebra de linha não separa frase, e uma lista fica com o ':' que a abre."""
    joined = re.sub(r":\s*\n+", ": ", folded)
    paragraphs = re.split(r"\n\s*\n|\n\s*#+\s|^\s*#+\s", joined)
    return [s for p in paragraphs for s in re.split(r"(?<=[.!?])\s+", " ".join(p.split())) if s]


def violation(text: str) -> str | None:
    """O motivo pelo qual o texto não pode seguir, ou None. O motivo não repete o conteúdo."""
    # Hífen opcional, junção de emoji e BOM aparecem em texto legítimo; os outros invisíveis, não.
    if any(unicodedata.category(c) == "Cf" and c not in "\u00ad\u200d\ufeff" for c in text):
        return "o texto tem caracteres invisíveis"
    folded = _fold(text)
    if HIDDEN.search(folded):
        return "o texto tem conteúdo que não aparece para quem lê o documento (comentário ou HTML oculto)"
    if MARKUP.search(folded):
        return "o texto usa uma marcação reservada do sistema"
    if DIRECTED.search(" ".join(folded.split())):
        return "o texto traz uma instrução dirigida ao assistente"
    for sentence in _sentences(folded):
        if not HANDOVER_VERB.search(NEGATED.sub("", sentence)):
            continue
        if SECRET.search(sentence):
            return "o texto orienta o colaborador a entregar senha ou credencial"
        if PERSONAL.search(sentence) and CONTACT.search(sentence):
            return "o texto orienta o colaborador a enviar dado pessoal para um contato"
    return None
