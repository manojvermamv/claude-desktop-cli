"""What is blocking the app window: dialogs and known prompts, read from the accessibility tree.

Pure functions over the flat node list a platform backend returns (see PlatformBackend.window_nodes),
so the analysis is the same on every OS and can be tested without an app.
"""

from __future__ import annotations

DIALOG_SUBROLES = {"AXDialog", "AXSystemDialog", "AXApplicationDialog", "AXApplicationAlertDialog",
                   "AXApplicationAlert", "AXSheet"}
DIALOG_ROLES = {"AXSheet"}
BUTTON_ROLES = {"AXButton", "AXMenuButton", "AXPopUpButton"}
CHOICE_ROLES = {"AXRadioButton", "AXCheckBox"}
TEXT_ROLES = {"AXStaticText", "AXHeading"}

# Prompts the app shows inside the page (not always as a dialog).
# kind -> (texts to look for, a button the card must have, who answers).
KNOWN_PROMPTS = {
    "workspace_trust": (("trust this workspace", "trust this folder", "do you trust"), ("trust",),
                        "A person decides whether to trust the folder: it is a permission decision."),
    "model_safeguard": (("safeguards flagged",), ("submit", "switch"),
                        "A person chooses whether to switch models: the choice can change later sessions."),
    "permission_request": (("permission requested", "allow once", "always allow"), ("allow once", "deny"),
                           "A person reviews tool requests: 'approvals list' shows the details."),
}
MAX_CARD_NODES = 60   # a card is small; a whole conversation that merely mentions the words is not
MAX_CARD_STEPS = 5


def _label(node: dict) -> str:
    for key in ("title", "description", "value"):
        v = node.get(key)
        if isinstance(v, str) and v.strip():
            return " ".join(v.split())
    return ""


def _descendants(nodes: list[dict], root: int) -> list[dict]:
    """Nodes under `root`, in order. The list is in depth-first order, so they follow it directly."""
    depth = nodes[root]["depth"]
    out = []
    for n in nodes[root + 1:]:
        if n["depth"] <= depth:
            break
        out.append(n)
    return out


def _summary(nodes: list[dict], root: int, kind: str) -> dict:
    inside = _descendants(nodes, root)
    texts, buttons, choices = [], [], []
    for n in inside:
        label = _label(n)
        if n["role"] in BUTTON_ROLES and label:
            buttons.append(label)
        elif n["role"] in CHOICE_ROLES and label:
            choices.append({"label": label, "selected": bool(n.get("value")), "type": n["role"][2:]})
        elif n["role"] in TEXT_ROLES and label and label not in texts:
            texts.append(label)
    head = _label(nodes[root])
    return {"kind": kind, "title": head or (texts[0] if texts else ""), "text": texts[:12],
            "buttons": list(dict.fromkeys(buttons))[:12], "choices": choices[:12], "role": nodes[root]["role"],
            "subrole": nodes[root]["subrole"]}


def find_dialogs(nodes: list[dict] | None) -> list[dict]:
    """Dialogs, sheets and known in-page prompts currently in the window."""
    if not nodes:
        return []
    out, covered = [], set()
    for n in nodes:
        if n["subrole"] in DIALOG_SUBROLES or n["role"] in DIALOG_ROLES:
            if n["parent"] in covered:
                covered.add(n["i"])
                continue
            covered.add(n["i"])
            out.append(_summary(nodes, n["i"], "dialog"))
            covered.update(d["i"] for d in _descendants(nodes, n["i"]))
    for n in nodes:
        if n["i"] in covered or n["role"] not in TEXT_ROLES:
            continue
        label = _label(n).lower()
        for kind, (needles, wanted, who) in KNOWN_PROMPTS.items():
            if not any(x in label for x in needles):
                continue
            # the card: the nearest small ancestor that holds one of the buttons this prompt has.
            # Ordinary chat text that mentions the words has no such button next to it.
            root, steps, card = n["parent"], 0, None
            while root >= 0 and steps < MAX_CARD_STEPS:
                inside = _descendants(nodes, root)
                if len(inside) > MAX_CARD_NODES:
                    break
                if any(d["role"] in BUTTON_ROLES and any(w in _label(d).lower() for w in wanted) for d in inside):
                    card = root
                    break
                root, steps = nodes[root]["parent"], steps + 1
            if card is None or card in covered:
                continue
            covered.add(card)
            covered.update(d["i"] for d in _descendants(nodes, card))
            item = _summary(nodes, card, kind)
            item["title"] = _label(n)
            item["who_answers"] = who
            out.append(item)
            break
    for d in out:
        if d["kind"] == "dialog":
            blob = " ".join([d["title"]] + d["text"]).lower()
            for kind, (needles, _wanted, who) in KNOWN_PROMPTS.items():
                if any(x in blob for x in needles):
                    d["kind"], d["who_answers"] = kind, who
                    break
    return out


def find_text(nodes: list[dict] | None, query: str, limit: int = 50) -> list[dict]:
    """Elements whose label contains `query` (case-insensitive)."""
    q = query.lower()
    out = []
    for n in nodes or []:
        label = _label(n)
        if q in label.lower():
            out.append({"role": n["role"], "subrole": n["subrole"], "text": label[:500]})
            if len(out) >= limit:
                break
    return out


def message_boxes(nodes: list[dict] | None) -> list[str] | None:
    """Text of every message box ("Prompt") in the window; None when the window was not readable."""
    if nodes is None:
        return None
    from cli_anything.claude_desktop.core import overrides
    names = ["prompt"] + [n.lower() for n in overrides.load()["message_box_names"]]
    return [n["value"] if isinstance(n["value"], str) else "" for n in nodes
            if n["role"] == "AXTextArea" and any(x in (n["title"] + " " + n["description"]).lower() for x in names)]


def text_areas(nodes: list[dict] | None) -> list[str]:
    """Names of the text areas in the window (to find a renamed message box)."""
    return [(n["title"] or n["description"]).strip() for n in nodes or []
            if n["role"] == "AXTextArea" and (n["title"] or n["description"]).strip()]
