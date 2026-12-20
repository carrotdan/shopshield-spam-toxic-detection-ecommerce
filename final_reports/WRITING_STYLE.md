# Writing Style Rules for the ShopShield AI Graduation Report

These rules come from a full reading of the sample thesis
`Khoa_luan_tot_nghiep_Pham_Hoang_Tri.docx` (677 paragraphs, 36 tables).
Read this file before writing or editing any chapter of the report.
The target is a clean, complete academic text that a grader can read
without access to the source code.

## 1. Voice and sentence style

- Write in plain academic English. Use the present tense for facts about the system, and the past tense for what was done (training, evaluation, tests).
- One idea per sentence. Keep sentences short. Use the active voice where it is natural ("The worker claims a batch", not "A batch is claimed by the worker").
- One paragraph carries one topic. Start with a topic sentence that states the point; then give evidence, numbers or explanation.
- Explain every term the first time it appears. Do not assume the reader knows the code or the project history.
- Use technical terms in the same form everywhere (for example *toxic* and *spam* as labels, *approve*, *review* and *hide* as decisions).
- No contractions ("do not", not "don't").
- No exclamation marks, no rhetorical questions, no marketing words ("powerful", "seamless", "revolutionary").
- Do not write process diary text ("in this step we first fixed..."). Report the design and the result.

## 2. Structure and headings

- Each chapter has numbered sections, two levels deep in most cases (3.1, 3.1.1). Do not add deeper levels unless the sample does.
- Headings are short noun phrases. No questions, no verbs in the imperative, no "How to ...".
- A section opens with one or two sentences that frame the content before the first table, figure or list. The opening must stand alone and say why the section exists.
- Each section ends with an interpretation sentence or paragraph, not with a bare table or list.
- Lists are only for real enumerations: steps of a procedure, a set of independent measures, a set of capabilities. Do not use bullets to replace connected explanation.
- For a procedure, use a numbered list with a short bold lead-in for each step, followed by one to three sentences of explanation.

## 3. Tables and figures

- Every table and every figure has a number and a caption: `Table 3.4. Moderation layers and their outputs.` or `Figure 3.1. System architecture of ShopShield AI.`
- Number captions per chapter, in order of appearance, with no gaps. A table on the list of tables must exist in the text, and the reverse.
- Table captions go **above** the table. Figure captions go **below** the figure. Use one consistent style (italic line in the Markdown draft).
- Every table and figure must be referenced in the prose before it appears: "Table 3.4 summarises the layers and their outputs." A reader must never meet an unexplained table.
- Captions are noun phrases. No full stop inside the title except at the end. No sentence captions. No repository paths in captions.
- A table must have a header row. Keep columns few and meaningful (the sample uses two to five columns, up to ten for the model comparison).
- Keep table cells short. Put full explanations in the prose, not in cells.
- Never repeat in prose the whole content of a table. The prose states the point and the trend; the table holds the detail.
- After a results table, write at least one interpretation paragraph: what the numbers mean, what explains them, what they imply for use. Do not only repeat the numbers.
- Never leave an empty table or a table row that promises data without a marker.

## 4. Numbers and claims

- Every number must come from a report, a data file or a code check. Never round a source number differently in two places, and never mix decimal and thousands separators.
- Give the denominator for a rate or count when it is not obvious: "30 false negatives out of 100 toxic reviews".
- Use "about" or "approximately" only for a true approximation, and say so. A measured value is written exactly as measured.
- State the source of the number in words inside the sentence, without repository paths: "the evaluation report", "the training history", "the model comparison on the balanced test set". No `reports/...`, no `docs/...`, no `backend/...`, no file names ending in `.py`, `.json`, `.csv` or `.md`.
- A result from a different source must never be presented as the main result. If a number is historical or replaced, either omit it or label it clearly as such.
- Compare numbers with a meaning: the size of the gap, the order, the direction. Do not list numbers without a verdict.
- When a difference is small compared with normal variation, say that it does not support a firm conclusion, and name what would be needed (more runs, confidence intervals).
- Percentages use one decimal place; scores use four decimal places only when the source has that precision; counts use thousands separators.

## 5. Honesty and limitations

- Report every measured result, including one that misses a target. State the target, the measured value and the failure plainly; do not soften it.
- State each data warning in its own clearly marked box: what was done, why, and what it means for the reading of the numbers.
- State plainly what was not done and not measured: no real user testing, one training run per model, no profiling, no public deployment. Put an explicit placeholder when a value must come from the author.
- Separate discovered problems from reported results. A table of issues has four columns: issue, evidence, effect, fix. Describe the evidence in words, not by file path.
- Mark assumptions as assumptions. When an example uses a guessed value (for example a hypothetical share of toxic reviews, or a package price), write that it is only for illustration.
- Do not claim a feature or a result that the system or the report does not contain. Remove a sentence rather than leave a claim that cannot be checked.
- Do not mention safety or evaluation parts that the project does not measure.

## 6. Technical description

- Explain the design in terms of components, responsibilities, inputs and outputs. Name a component in words ("the inference service", "the moderation worker"). Do not give repository paths.
- Do not paste code, SQL, JSON or configuration dumps into the report. Describe the rule or the field in a sentence or a table cell. Terms such as "the policy is stored as a JSON document" are fine; a raw block is not.
- If a function or class is central to the design, name it once in plain text and explain what it does ("a custom weighted binary cross-entropy loss").
- Describe a flow as a short sequence: who sends what, which layer acts, what is stored. Refer to the matching figure.
- For parameters and limits, use a table. For reasons and behaviour, use prose.
- Be careful with statements of parity or equivalence. Only write "the same function is used for training and serving" when that is true.

## 7. Consistency between chapters

- Table and figure numbers are per chapter, and every reference uses the full number.
- A figure or table from another chapter is cited by its number ("as shown in Table 3.13"), never copied again.
- The same quantity has the same value in every chapter. When a new check changes a number, check the abstract, introduction, results and conclusion too.
- Chapter 3 describes the design; Chapter 4 gives results; Chapter 5 gives the conclusions. Do not put raw results in Chapter 3 without saying what they show, and do not repeat the design in Chapter 4.
- The findings listed in Chapter 4 must also appear in the conclusion and in the limitations.

## 8. Final check before a chapter is accepted

1. Does every table and figure have a correctly numbered caption, placed above a table and below a figure?
2. Is every table and figure cited in the prose before it appears?
3. Does every table have at least one sentence of interpretation after it?
4. Are all numbers correct against their source, with the same rounding everywhere?
5. Is every claim about the system true in the code or in a report?
6. Are there no repository paths, no code blocks, no internal report names and no process diary text?
7. Are targets that were missed, unmeasured items and assumptions stated plainly?
8. Are the term forms, units and separators consistent across the chapter and the whole report?

## 9. Lessons from the Chapter 4 review (apply to every chapter)

These problems were found in a full draft of Chapter 4 and fixed. Check for them before a draft is shown to the author.

### 9.1. Voice

- Do not open every section with the same frame ("This section reports...", "This section describes..."). Vary the first sentence, or start with the point itself.
- Do not write a paragraph as a run of short "The ..." sentences with no link between them (log style). Group the facts into a narrative: what was checked, what the result was, what it means.
- Do not drop a definition of a term in the middle of a results paragraph. Define terms once, in Chapter 2 or 3, and only use them in Chapter 4.
- Do not end a section with a slogan-like sentence or repeat the same sentence frame ("The gain is ... The gain is ...").
- Do not open a chapter intro with a list of "This chapter reports... It also outlines..." sentences. State the content in one natural sentence.

### 9.2. Presentation

- Do not present a demonstration as a numbered how-to list in the imperative ("Seed the reviews. Check the storefront."). Describe the cycle in prose. Use a numbered list only for steps that were done and reported as steps, with a bold lead-in and one to three sentences per step.
- A table column such as "What it shows" must not carry conclusions or claims that were not measured ("Every hide is reversible"). A table describes the case and the response; the judgement goes in the interpretation paragraph.
- Cite each figure once before it appears, and interpret it once after. Do not reference panel (a) in one subsection and panel (b) in another before the figure is shown.
- Do not repeat the same numbers, prices or comparisons in two sections. Put them once and cite the section from the second place.
- When a section title promises an analysis (for example "Cost and resource use"), give the analysis or a clear placeholder; do not fill the section with numbers already shown earlier.
- Split a dense section along one clear order: data, method, warning, result. A safety or robustness evaluation that was run separately belongs in its own subsection, not at the end of the setup subsection.
- Do not restate a table in prose. One interpretation paragraph is enough.

### 9.3. Wording and terms

- Keep one name per concept across all chapters (for example "word-occlusion explanations" or "the explanation backlog limit"). Fix the term once in Chapter 3 and reuse it exactly.
- Avoid vague pronouns ("It is met at both batch sizes") and imprecise claims ("reach a human through hide or review" when auto-hide is meant). Say what happens to the item.
- Do not write a cause that is not a cause ("This gap comes from one run per model" when the point is that one run cannot support a conclusion).
- Do not describe internal work in the report ("the audit report records the test and linter commands", a full changelog list of fixes). Report the result and the effect.
- A comparative claim about competitors needs a source in the report (cite the comparison table in Chapter 2). Do not add a feature comparison that the table does not support.
- Do not state a planned or future arrangement as a fact ("training uses a free GPU tier") without saying it is an assumption.
- Do not leave code names, error codes, variable names, settings or keyboard shortcuts in backticks. Write them in words, or as plain text when a value or key is needed. Examples from Chapter 3: `pipeline_error` becomes "the error is recorded"; `degraded_no_model` becomes "the decision records that the model was unavailable"; `worker_busy` becomes "returns 504 when the worker is busy"; `mode_review_only` becomes "records that review-only mode caused the change"; and `J` and `K` become plain J and K. Examples from Chapter 5: `EXPLAIN_MAX_BACKLOG=50` becomes "the explanation backlog limit set to 50 in the deployment configuration"; and `neg_legit`, `rating` and `reports/eval_2026-12-18.md` become "no category for legitimate criticism and no rating column, so the main evaluation cannot measure safety on legitimate criticism on that split". API route tables may show routes as plain text without backticks and without a version prefix.

### 9.4. Cross-chapter check

- After changing a section number or completing a section, search the other chapters for references to it (section numbers, "still incomplete", "to be added") and update them in the same edit.
- If Chapter 4 gains a business model, Chapter 5 must not say the business model is incomplete.
