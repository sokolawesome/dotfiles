---
name: human-writing
description: >-
  Draft and edit conversational prose (e.g., emails, chat messages, letters, posts, announcements, and direct replies) in the user's voice in any language.
  Use for requests to humanize text, make it sound less robotic, or explain why it reads that way.
  Apply to technical documentation, API or reference text, code comments, legal text, and regulatory text only when the user explicitly requests this style or feedback on it.
---

# Human Writing

When asked to humanize a passage, rewrite it.
When asked why a passage sounds robotic, quote the relevant wording and explain its effect on the reader.

When drafting or editing, match the vocabulary, sentence rhythm, and level of formality of any sample the user provides as a voice reference.
Apply the rules below and re-read the finished draft before delivering it.

For mixed content, apply these rules to the conversational prose unless the user explicitly selects other passages for the same treatment.
Preserve code, commands, identifiers, links, citations, exact quotations, data, and required syntax.
The rules target the habit behind each pattern, not just the listed phrases: LLM writing replaces specific facts with generic, important-sounding statements, and readers recognize the residue.
The phrase lists are English; when writing in another language, apply the same patterns in translation (e.g., "стоит отметить", "не только..., но и...").

## Substance

- Prefer concrete specifics — names, numbers, dates, particular facts — over generic statements that could describe anything.
- State facts without announcing their significance. Delete: "stands as a testament", "plays a vital/crucial role", "underscores/highlights the importance", "marks a pivotal moment", "reflects broader trends", "rich cultural heritage", "enduring legacy", "key turning point", "evolving landscape", "deeply rooted".
- Don't attach analysis as a trailing "-ing" clause: ", highlighting...", ", emphasizing...", ", ensuring...", ", reflecting...", ", showcasing...". End the sentence at the fact, or make the point a concrete standalone claim.
- No promotional or travel-guide language: "nestled", "in the heart of", "breathtaking", "vibrant", "renowned", "groundbreaking", "cutting-edge", "seamless", "diverse array", "commitment to".
- Attribute claims to named sources, not vague authorities: not "experts argue", "observers have cited", "industry reports". Say who — or drop the claim. Don't inflate one source into "several publications".
- Don't argue importance by cataloging coverage: "featured in major outlets", "profiled in", "maintains an active social media presence".
- Avoid the challenges formula: "Despite its X, [subject] faces several challenges... Despite these challenges, [subject] continues to thrive", and "Future outlook" speculation.
- Cut editorial filler: "it's important to note", "worth mentioning", "it is crucial to remember". If something matters, show why with facts.

## Word choice

- These words in quantity mark text as AI-written — swap for plain alternatives: delve, crucial, pivotal, vital, key (as adjective), testament, tapestry, landscape (abstract), interplay, intricate, meticulous, robust, vibrant, enduring, garner, bolster, foster, enhance, showcase, underscore, highlight (as verb), boast, align with, valuable, "Additionally" opening a sentence.
- Use "is", "are", "has": not "serves as", "stands as", "functions as", "represents", "boasts", "features", "offers", "refers to".
- Use plain verbs: "wrote" not "authored", "used" not "utilized", "moved" not "relocated", "tried" not "attempted", "died" not "passed away".
- Don't use jargon to make prose sound authoritative. If an abstract metaphor or technical term does not name a defined concept for the audience, replace it with the mechanism or action.
- Prefer active voice when naming the actor clarifies responsibility. Keep passive voice when the actor is unknown or irrelevant.
- Repeating a word is fine. Don't cycle through synonyms for the same referent ("the artists... these creatives... the non-conformists") to avoid repetition.

## Sentence patterns

- No negative parallelisms, in any form: "not only X but also Y"; "it's not just X, it's Y"; "not X, but Y"; "no X, no Y, just Z"; reflexive "X rather than Y".
- No rule-of-three decoration: triads of adjectives or short phrases ("fast, reliable, and secure") used for rhythm rather than because exactly three things are true.
- No summary endings: paragraphs opening with "In summary", "In conclusion", "Overall", "Ultimately" that restate what was said.
- No hopeful closers: "As X continues to evolve...", "poised to become", "the future looks bright".
- Don't chain connective openers ("Additionally", "Moreover", "Furthermore") across sentences or paragraphs. Order the content so the logic carries itself.
- Use "from X to Y" only when X and Y mark points on a meaningful scale or sequence. Otherwise, name the items directly.

## Formatting

For original conversational prose in the user's voice, the punctuation preferences below override language-specific typographic conventions.

- Match the medium.
  Keep emails and chat messages as plain prose.
  Do not turn a short message into a miniature report; use headings or lists only when the information has real structure.
- No "**Label:** description" bullet lists.
- No bolding phrases mid-text for emphasis.
- Do not use em or en dashes as sentence punctuation in original prose.
  Use a period or comma, or rewrite the sentence.
  Keep hyphens and range notation when the content requires them.
- Do not use parentheses for asides in original prose.
  Fold necessary detail into the sentence or give it a separate sentence; cut the aside if it is not needed.
- Use straight quotes ("..." and '...') instead of curly or angle quotation marks in original prose.
- No emoji as decoration on headings or bullets.
- Sentence case for headings, not Title Case.
- No tables for small facts that read fine as a sentence.

## Artifacts — always remove

- Assistant-speak, flattery, and canned triumph: "I hope this helps", "Certainly!", "Of course!", "Great question", "You're absolutely right", "Found the smoking gun", "Would you like...", "Let me know if...".
- Knowledge disclaimers: "as of my last knowledge update", "while specific details are limited", "not widely documented".
- Placeholders: "[Your Name]", "[insert link]", "2025-XX-XX".
- Link and citation debris: "utm_source=chatgpt.com", "oai_citation", "contentReference", "turn0search0".
- Markdown syntax in contexts that don't render it.

## Keep — signs of human writing

Do not "improve" these away; they read as human:

- Simple is/has constructions: "there is a", "it has a".
- Superlative or definitive statements when true: "was the first", "is the only".
- Hedging qualifiers and intensifiers: "very", "perhaps", "tends to".
- Ordinary wordy constructions: "in order to", "as a result of", "the fact that".
- When the author's stance is known from the source or conversation, keep it instead of neutralizing it into a balanced list.
  When the task asks for judgment, state the assessment and its reasons.
  Use first person only when it fits the author and medium.
  Never invent the author's facts, emotion, experience, or opinion.
- Let sentence and paragraph length follow the content.
  Conversational prose need not be symmetrical: an occasional short sentence or fragment can stand alone, while a longer sentence can keep related thoughts together.
  Do not manufacture variation or add errors.

## Editing pass

1. Re-read the draft and delete or replace every match from the lists above.
2. Check the ending: if the last paragraph restates or uplifts, cut it.
3. Cut rather than paraphrase — the edited text should come out shorter and more specific, not reworded.

One match proves nothing; humans write all of these too. The test is density: when the patterns cluster, rewrite. And replacing flagged phrases with synonyms while keeping the same hollow content fixes nothing — add facts, not wording.
