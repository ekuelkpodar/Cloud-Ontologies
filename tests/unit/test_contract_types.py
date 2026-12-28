"""The TypeScript generator behind apps/web/src/api/generated.ts: one JSON Schema node in, one TypeScript type out."""
import pytest

from aci.contracts import _ts, openapi_document, typescript_types

REF = {"$ref": "#/components/schemas/Edge"}


@pytest.mark.parametrize("schema, expected", [
    ({"type": "string"}, "string"),
    ({"type": "integer"}, "number"),
    ({"type": ["string", "null"]}, "string | null"),
    ({"type": "string", "enum": ["a", "b"]}, '"a" | "b"'),
    ({"type": "boolean", "const": False}, "false"),
    (REF, "Edge"),
    ({"anyOf": [{"type": "null"}, REF]}, "null | Edge"),
    ({"oneOf": [{"type": "string"}, {"type": "integer"}, {"type": "number"}]}, "string | number"),     # no duplicate member
    ({"type": "array", "items": {"type": "string"}}, "string[]"),
    ({"type": "array", "items": {"type": ["number", "null"]}}, "(number | null)[]"),                    # a union is bracketed
    ({"type": ["array", "null"], "items": {"type": "string"}}, "string[] | null"),
    ({"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2}, "[number, number]"),   # fixed length: a tuple
    ({"type": "array", "items": {"type": "integer"}, "minItems": 1, "maxItems": 2}, "number[]"),
    ({"type": "object"}, "Record<string, unknown>"),
    ({"type": ["object", "null"]}, "Record<string, unknown> | null"),
    ({"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}}, "Record<string, string[]>"),
    ({}, "unknown"),
    (True, "unknown"),
])
def test_one_schema_node_becomes_one_type(schema, expected):
    assert _ts(schema) == expected


def test_object_members_are_optional_unless_required_and_odd_names_are_quoted():
    text = _ts({"type": "object", "required": ["from"],
                "properties": {"from": {"type": "integer"}, "late-correction": {"type": "string"}, "class": {"type": "string"}}})
    assert text.splitlines() == ["{", "  from: number;", '  "late-correction"?: string;', "  class?: string;", "}"]


def test_a_description_cannot_end_the_comment_it_is_written_into():
    text = _ts({"type": "object", "required": ["a"], "properties": {"a": {"type": "string", "description": "ends */ here\nsecond line"}}})
    assert "/** ends * / here second line */" in text and text.count("*/") == 1


def test_conditions_on_an_object_do_not_hide_its_members():
    # Experiment and QuestionAnswer carry if/then rules next to their properties; the members must still be typed.
    text = _ts({"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}, "allOf": [{"if": {}, "then": {}}]})
    assert "a: string;" in text


def test_the_generated_file_types_every_schema_and_joins_responses_that_differ_by_status_code():
    doc = openapi_document()
    text = typescript_types(doc)
    for name in doc["components"]["schemas"]:
        assert f"export interface {name} " in text or f"export type {name} = " in text, name
    assert '"GET /v1/questions/{number}": QuestionAnswer | QuestionJob;' in text
    assert text.count("{") == text.count("}") and text.startswith("// GENERATED")
