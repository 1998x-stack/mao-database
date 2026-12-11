"""Strict structural validation before any graph records are written."""
NODE_TYPES = {"person", "organization", "location", "event", "document", "date"}
EDGE_TYPES = {"attended", "presided", "sent_to", "wrote", "met_with",
              "discussed_with", "ordered", "approved", "located_in",
              "travels_to", "mentioned_in"}


class ExtractionError(RuntimeError):
    """An extraction failed; never mark the corresponding entry complete."""


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_result(result):
    if not isinstance(result, dict) or not all(
            isinstance(result.get(key), list) for key in ("nodes", "edges")):
        raise ExtractionError("Expected nodes and edges arrays")
    ids = set()
    for node in result["nodes"]:
        if not isinstance(node, dict) or not all(
                _nonempty(node.get(key)) for key in ("id", "name", "type")):
            raise ExtractionError("Invalid node fields")
        if node["type"] not in NODE_TYPES or node["id"] in ids:
            raise ExtractionError("Invalid node type or duplicate local ID")
        ids.add(node["id"])
        if "aliases" in node and not (
                isinstance(node["aliases"], list) and
                all(_nonempty(a) for a in node["aliases"])):
            raise ExtractionError("Invalid aliases")
        if "date" in node and not _nonempty(node["date"]):
            raise ExtractionError("Invalid node date")
    for edge in result["edges"]:
        if not isinstance(edge, dict) or not all(
                _nonempty(edge.get(key)) for key in ("source", "target", "type", "evidence")):
            raise ExtractionError("Invalid edge fields or missing evidence")
        if edge["source"] not in ids or edge["target"] not in ids:
            raise ExtractionError("Edge references unknown node")
        if edge["type"] not in EDGE_TYPES:
            raise ExtractionError("Unexpected relation type")
    return result
