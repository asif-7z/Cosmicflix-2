import json
import re


class MetadataEnrichmentError(RuntimeError):
    """Raised when Gemma cannot return valid interpretive metadata."""


LIST_FIELDS = ('themes', 'keywords', 'story_elements', 'content_tags', 'recommendation_context')
STRING_FIELDS = ('short_description', 'semantic_description', 'mood')
ALLOWED_FIELDS = set(STRING_FIELDS + LIST_FIELDS)


def _parse_json(text):
    try:
        return json.loads(text)
    except (TypeError, json.JSONDecodeError):
        match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text or '', re.DOTALL | re.IGNORECASE)
        if not match:
            match = re.search(r'\{.*\}', text or '', re.DOTALL)
        if not match:
            raise MetadataEnrichmentError('Gemma did not return a JSON object.')
        try:
            return json.loads(match.group(1) if match.lastindex else match.group(0))
        except json.JSONDecodeError as error:
            raise MetadataEnrichmentError('Gemma returned invalid JSON.') from error


def _clean_list(value, field):
    if not isinstance(value, list):
        raise MetadataEnrichmentError(f'Gemma returned an invalid {field} field.')
    output = []
    for item in value[:16]:
        if not isinstance(item, str):
            continue
        item = ' '.join(item.split())[:100]
        if item and item.casefold() not in {entry.casefold() for entry in output}:
            output.append(item)
    return output


def validate_enrichment(data):
    if not isinstance(data, dict):
        raise MetadataEnrichmentError('Gemma returned an invalid metadata object.')

    output = {}
    for field in STRING_FIELDS:
        value = data.get(field, '')
        if not isinstance(value, str):
            raise MetadataEnrichmentError(f'Gemma returned an invalid {field} field.')
        output[field] = ' '.join(value.split())[:1000 if field == 'semantic_description' else 320]
    for field in LIST_FIELDS:
        output[field] = _clean_list(data.get(field, []), field)
    return output


def generate_enrichment(factual_metadata):
    """Generate only interpretive fields, grounded in the selected TMDB facts."""
    if not isinstance(factual_metadata, dict):
        raise MetadataEnrichmentError('TMDB metadata must be an object.')

    grounded_facts = {
        key: factual_metadata.get(key)
        for key in ('title', 'media_type', 'overview', 'genres', 'release_date', 'runtime', 'episode_run_time', 'original_language')
        if factual_metadata.get(key) not in (None, '', [], {})
    }
    if not grounded_facts.get('title') or not grounded_facts.get('overview'):
        raise MetadataEnrichmentError('Select a TMDB title with an overview before requesting enrichment.')

    prompt = f"""
You enrich CosmicFlix catalog metadata. The input below is factual source data from TMDB.
Return exactly one valid JSON object and no markdown. Do not return factual fields.
Do not add or restate cast, director, release dates, runtime, ratings, or an official synopsis.
Only infer interpretive themes and recommendation semantics from the supplied overview.
Do not assert plot events or facts not present in the overview. If uncertain, use an empty string or array.

Required JSON schema:
{{
  "short_description": "Interpretive, non-official summary, at most 280 characters",
  "semantic_description": "Search-oriented interpretation grounded in the overview",
  "mood": "Brief mood description",
  "themes": ["theme"],
  "keywords": ["keyword"],
  "story_elements": ["story element"],
  "content_tags": ["tag"],
  "recommendation_context": ["descriptive similarity cue"]
}}

TMDB FACTS:
{json.dumps(grounded_facts, ensure_ascii=False)}
""".strip()

    try:
        from ai.rag.llm import generate_text
        generated = generate_text(prompt, max_new_tokens=500)
    except Exception as error:
        raise MetadataEnrichmentError('The existing Gemma model could not generate metadata.') from error

    return validate_enrichment(_parse_json(generated))
