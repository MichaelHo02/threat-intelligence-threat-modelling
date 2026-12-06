# Review log: fresh-context reviewer (constructive + adversarial)

## Authors

Role: rigorous reviewer (combine constructive + adversarial) for an Apart Research sprint submission (Track 2: Threat Modelling; judged 1-5 on Impact Potential & Innovation, Execution Quality, Presentation & Clarity; main text ≤8 pages, abstract 150-250 words, required Limitations and Dual-Use appendix).

Paper source: /Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/cross-lingual-threat-modelling/output/paper/main.tex
Compiled PDF: same folder, main.pdf (read text via python with pymupdf at /Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/.venv/bin/python, or read the .tex; numbers come from generated/results.tex via \res{key}).
Supporting evidence you may check: cross-lingual-threat-modelling/input/ideas/language-diversity-threat-modelling-design.md (pre-registration), cross-lingual-threat-modelling/results/gpt-4.1-mini-2025-04-14/analysis_R1_test.json and explore_test.json, results/gpt-4.1-2025-04-14/analysis_R1_test.json, output/baseline_reproduction.md, harness/*.py. Do NOT edit any file.

Review for: (1) claims not supported by the numbers, or overclaiming (especially exploratory vs pre-registered); (2) statistical/method issues; (3) internal inconsistencies between abstract, results, discussion, conclusion and the generated numbers; (4) clarity/structure/writing as a researcher would write (no jargon labels like RQ1); (5) missing items required by the sprint; (6) what would most raise the judging score within remaining hours (no new big experiments).

Output (≤900 words): Summary verdict + score estimate per criterion; then a numbered list of issues, each tagged [MAJOR]/[MINOR], with location (section/line or quote) and a concrete fix. Be specific and verifiable; quote numbers you checked.

## Reviewer

**Verdict:** The study is solid and well executed, with an honest pre-registered null result. Most of the remaining risk is wording that claims more than the numbers show, plus a few pre-registration deviations that are mislabelled or not reported. Main text ends on p.8 (References start p.9). The abstract is about 229 words. The Limitations and Dual-Use appendix is present. Sprint format is compliant.

**Score estimate (1–5):**
- **Impact & Innovation: 3.** The angle is novel. The link to SL5 / AI data centres is asserted, not shown.
- **Execution: 4.** It has a reproduction, pre-registration, compute matching, a replication and a validity check. It loses points for the gaps in issues 2, 4 and 5.
- **Presentation: 3.5.** The writing is dense, uses R1/R2/R3 jargon and has no repository link.

**Issues**

1. **[MAJOR] The GPT-4.1 replication contradicts "as good as".** The abstract's last sentence says "more English samples are as good as translation", and the abstract also says the replication "points the same way". In GPT-4.1 the difference is −4.4 pp, CI [−8.7, −0.3], raw p=0.043. That CI lies outside the ±5 pp equivalence margin, so a TOST would fail. English is *better* there, not equivalent. **Fix:** write "at least as good as". State −4.4 pp in the abstract. Report the GPT-4.1 TOST as not equivalent.

2. **[MAJOR] Holm correction is applied to the single primary endpoint.** `RQ2` Holm-corrects the primary CWE contrast together with the ATT&CK and two mono-average contrasts. The mono-average contrasts are not part of H2. This turns GPT-4.1's p=0.043 into 0.174. **Fix:** report the primary contrast unadjusted, since it is the one pre-registered primary test. Correct only the secondary endpoints. In the text, explain why the bootstrap CI can exclude 0 while the Wilcoxon test is not significant.

3. **[MAJOR] "The mechanism is volume" is causal language from a sensitivity analysis, and one result runs against it.** Abstract and §4.3 "Reading" say this. In the data, the Russian-only pool has *fewer* CWEs than the English pool (21.1 vs 22.7) but *higher* recall (50.9 vs 48.8). It also has higher ATT&CK recall (48.3 vs 43.2). **Fix:** say "is largely explained by volume". Mention the Russian pool, and soften the "spend on English samples" recommendation in the Conclusion.

4. **[MAJOR] The pre-registration labels are wrong in both directions.**
   - Size-matched recall was *pre-specified* as a sensitivity analysis (design doc: "Report recall at matched count as a sensitivity analysis"; §9 `RQ2_size_check`). The paper calls it "exploratory". Relabel it as pre-specified. This strengthens the ATT&CK result: +4.8 pp, Holm p=0.013.
   - The representation contrasts were pre-registered as "exploratory, two-sided" (H3). §4.4 says "(pre-registered; …)". Write "pre-specified exploratory".

5. **[MAJOR] Pre-registration deviations are not declared.**
   - The planned mixed-effects logistic regression robustness check (`hit ~ lang + (1|scenario)`) is not reported.
   - The planned 20-item *human* rater subset was replaced by an LLM second rater.
   - H4 (cross-language Jaccard lower than within-language) is never stated as a hypothesis or given a verdict. The direction is supported, but it is significant only in GPT-4.1 (0.280 vs 0.270, p=0.003), not in 4.1-mini (p=0.135).

   **Fix:** add a three-line "Deviations from pre-registration" paragraph in Methods.

6. **[MAJOR] The detection-gap claims go beyond the evidence.** §4.6 says "These are the classes most relevant to protecting model weights in an SL5-style data centre" and "no amount of … diversity surfaced them". Neither has support. 48 generations is not "no amount". Exact code matching also cannot tell a missed threat from a mislabelled one, and CWE-223 and CWE-272 are obscure labels. **Fix:** soften the wording, add the labelling caveat, and cite RAND (`nevo2024weights`) for the relevance claim or drop it.

7. **[MAJOR] The strongest actionable finding is underused.** Recall rises from 28.2% at k=1 (English) to 48.8% at k=4. The union of all 48 generations finds 79.1% of gold CWE occurrences. For a fixed-budget threat-modelling practice, *sampling* is the lever. This raises the Impact score at no extra cost. **Fix:** put it in the abstract and Conclusion as the positive result.

8. **[MINOR] Discussion, sentence 3: "the baseline reproduction and the strict-scoring variant agree" is unclear.** No strict-vs-substring comparison is reported for the experiment. `single_run_by_lang` has `acse_cwe` (EN 38.6) next to strict `cwe` (36.8) in GPT-4.1. **Fix:** report that comparison or delete the sentence.

9. **[MINOR] "Per threat listed" (abstract and Contribution 3) describes the method wrongly.** Size-matching downsamples *distinct codes in the pool*, not threats. **Fix:** "per distinct code".

10. **[MINOR] "Once pool size is equalised, the sign flips" overreaches for CWE.** The attack-tree CWE result is −0.5 pp, and the direct-JSON CWE result is +2.9 pp with p=0.14. **Fix:** limit the claim to ATT&CK.

11. **[MINOR] "Precision against gold is the same" is not tested equivalence.** The difference is +1.0 pp, CI [−0.2, +2.1]. **Fix:** "did not differ significantly".

12. **[MINOR] Validity judge.** "Invalid rates are higher for Vietnamese and Chinese" rests on 5/40 and 4/40 vs 1/40, which is not significant. Also, GPT-4.1 judging GPT-4.1-mini output risks same-family bias. **Fix:** hedge the claim and name this bias.

13. **[MINOR] The Discussion's "holds across three output representations and two model sizes" hides what the replication covered.** The GPT-4.1 replication ran direct JSON only (480 outputs). The raw cross-lingual results for prose-then-JSON (−4.5) and attack trees (−5.3) exist in `results.tex` (`rawCrossR2`, `rawCrossR3`) but are never cited. **Fix:** cite them and state that the replication covered direct JSON only.

14. **[MINOR] Bug in a generated number.** `res@sizeCI` = [−305.8, −97.5]. The JSON value is [−3.06, −0.98], so the value is scaled ×100 by mistake. It is not cited in the text, but fix `fill_paper.py` before anyone uses it.

15. **[MINOR] Presentation.**
    - Replace R1/R2/R3 and "mono-L union" in the prose with the plain names ("direct JSON", "prose-then-JSON", "attack tree", "English-only pool").
    - §4.5 (Agreement) repeats §4.3. Merge them.
    - Split the long "Reading." paragraph into "Primary result" and "Why".
    - State the default temperature as T=1.

16. **[MINOR] No repository URL.** Contribution 4 promises an "open harness", and Appendix B points to `harness/prompts/`, but there is no link. Add it.

17. **[MINOR] Reproduction caveat.** The 60 reserve scenarios differ from the paper's 100, so a combined SE that assumes independent samples is approximate. CWE comes out +5.0 pp (1.70 SE) and OWASP 2.07 SE, so "within about two SE" is borderline. Add one clause noting this.

**Highest return in the remaining hours, no new experiments:** issues 1, 2, 4, 5, 7 and 16. All are edits to wording or to already-computed numbers. For issue 2, `fill_paper.py` may need a small change to output the unadjusted primary p.

**Not done:** I did not spot-check citations. Files I checked:
- `/Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/cross-lingual-threat-modelling/output/paper/main.tex`
- `/Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/cross-lingual-threat-modelling/output/paper/generated/results.tex`
- `/Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/cross-lingual-threat-modelling/input/ideas/language-diversity-threat-modelling-design.md`
- `/Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/cross-lingual-threat-modelling/results/gpt-4.1-mini-2025-04-14/analysis_R1_test.json`
- `/Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/cross-lingual-threat-modelling/results/gpt-4.1-mini-2025-04-14/explore_test.json`
- `/Users/nanh/Documents/INT_PROJECTS/threat-intelligence-threat-modelling/cross-lingual-threat-modelling/results/gpt-4.1-2025-04-14/analysis_R1_test.json`

## Authors

The coordinator sent a message while you were working:
Thanks, the review was sharp. I revised main.tex and recompiled main.pdf (same paths); generated/results.tex was regenerated. Please re-review.

Accepted and done: #1 (abstract now says English ahead in GPT-4.1, -4.4pp CI; "at least as good"; GPT-4.1 TOST reported as not equivalent, p=0.314); #2 (primary reported unadjusted, p=0.872; secondaries Holm; GPT-4.1 raw p=0.043 reported); #3 ("largely explained by volume"; Russian-only pool counterexample added); #4 (size check relabelled pre-specified sensitivity analysis; format contrasts "pre-specified as exploratory"); #5 (new "Deviations from the registration" paragraph: no mixed-effects model, LLM second rater instead of human, size check implementation; agreement hypothesis stated with verdict); #6 (gaps softened, exact-code mislabelling caveat, RAND citation); #7 (sampling k=1→4 and 79.1% ceiling in abstract, a "Coverage ceiling" subsection, conclusion); #8 (sentence removed); #9 ("per distinct code"); #10 (sign-flip claim restricted to ATT&CK, CWE described as mixed); #11 ("did not differ significantly"); #12 (judge language difference hedged with counts, same-family bias noted); #13 (raw R2/R3 cross deltas cited; replication scope stated); #14 (sizeCI bug fixed in fill_paper.py); #15 (R1/R2/R3 and mono-L replaced with plain names in prose; agreement merged into the pools section; Primary/Replication/Why split; T=1 stated); #17 (reproduction caveat added to Limitations).

Declined: #16 (repository URL). The authors explicitly asked to remove the Code and Data section; that's an author decision. If you think a missing link materially hurts the score, say so and I'll pass it to them, but I won't override it.

Please check: (a) whether each fix is adequate and numbers in text match generated/results.tex; (b) any new problems introduced; (c) remaining MAJOR issues. End with an explicit line: "AGREE: ready" or "NOT YET: <issues>". ≤500 words. Do not edit files.

Address this before completing your current task.

## Reviewer

**Re-review: almost ready, one major fix left.** Every number cited in the revised text matches `generated/results.tex`. I found no red [TBD] placeholders in `main.pdf`. The abstract is about 227 words. The conclusion is on p.8 and References start on p.9, so the page limit holds.

**(a) Fixes I accepted**
- **#1:** −4.4 pp, CI [−8.7, −0.3], raw p=0.043. The GPT-4.1 equivalence test gives p=0.314 (not equivalent) and is reported.
- **#2:** primary p=0.872, reported unadjusted.
- **#3:** the Russian-only pool has fewer distinct CWEs (21.1 vs 22.7) but higher recall (50.9% vs 48.8%).
- **#4, #5:** the "Deviations from the registration" paragraph is clear, and the agreement hypothesis now has a verdict.
- **#6, #7:** the sampling numbers match (28.2→48.8%, 29.0→43.2% for ATT&CK, 79.1% for all 48 generations).
- **#8–#12, #15, #17.**
- **#14:** `sizeCI` is now [−3.1, −1.0], which matches the JSON.

**(b) New or remaining problems**

1. **[MAJOR] The text claims a null for prose-then-JSON and attack trees that the data do not show.**
   - **Where:** the Discussion says "The null holds for three output formats with GPT-4.1-mini". The Results say "The same pattern appears in the other two formats".
   - **What the data show** (`explore_test.json`):
     - Prose then JSON: −4.5 pp, 90% CI [−7.9, −1.1], equivalence p=0.35.
     - Attack trees: −5.3 pp, 90% CI [−8.4, −2.1], equivalence p=0.62.
   - In both formats the CI excludes 0 and equivalence fails, so English is ahead, not tied.
   - **Fix:** give these CIs in the text. Rewrite the Discussion as: "the cross-lingual pool is never ahead; in the prose-then-JSON and attack-tree formats and with GPT-4.1, English is ahead." The primary direct-JSON result is the only equivalence.

2. **[MINOR] "never helps … sometimes hurts" (end of Replication paragraph) clashes with the size check.**
   - The size check shows ATT&CK gains at equal pool size: +4.8 pp, Holm p=0.013.
   - **Fix:** write "never raises recall at a fixed number of generations".

3. **[MINOR] Abstract wording.**
   - "equivalent within ±5 pp" needs "(exploratory)", because the equivalence test was added after registration.
   - In "The gap is largely explained by volume", it is unclear which gap is meant. Write "English's advantage".

4. **[MINOR] Inconsistency left by declining #16.** The paper refers to a repository it never links:
   - Appendix B: "The full templates are in the repository (`harness/prompts/`)".
   - Dual-use appendix: "We release prompts, scorers and aggregated metrics".
   - LLM statement: "scripts in the project repository".

   Judges cannot verify any of these. My view: the missing link costs a little on Execution (reproducibility), not much on the overall score. Pass it to the authors as a recommendation. If they still decline, change the wording to "available from the authors on request" so the text does not promise something it cannot deliver.

5. **[MINOR] The Conclusion's recommendation of prose-then-JSON rests on validity alone.** No format effect on recall survived correction. Add "for validity" so readers do not assume a recall gain.

**(c) Remaining major issues:** only item 1. It is a text-only fix, about 10 minutes, with no new analysis.

NOT YET: #1 (the claimed null for prose-then-JSON and attack trees contradicts their 90% CIs, which exclude 0); minors 2–5 recommended.

## Authors

The coordinator sent a message while you were working:
Round 3. All five items accepted and applied in main.tex (recompiled: refs still start p9, no TBD):
1 [MAJOR] Results Replication paragraph now: "With GPT-4.1-mini in the other two formats English is also ahead: −4.5 pp (90% CI [−7.9, −1.1]; TOST p=0.352) for prose then JSON and −5.3 pp (90% CI [−8.4, −2.1]; TOST p=0.621) for attack trees. Both intervals exclude zero, and neither is equivalent. ... only the direct-JSON result with GPT-4.1-mini is an equivalence." Discussion now: "The cross-lingual pool is never ahead. It is equivalent to the English pool only for direct JSON with GPT-4.1-mini; for the prose-then-JSON and attack-tree formats, and in the GPT-4.1 replication, English is ahead." (new macros rawCrossR2CI/R3CI/Tost generated from explore_test.json.)
2 "never raises recall at a fixed number of generations" (removed "sometimes hurts").
3 Abstract: "equivalent within ±5 pp (exploratory test)"; "English's advantage is largely explained by volume".
4 Repository references reworded to "available from the authors on request" (Appendix B, dual-use, LLM statement).
5 Conclusion: "on more samples, and on a prose-then-JSON format for validity, rather than on translation."
Please re-check main.tex / main.pdf and reply ≤300 words ending with "AGREE: ready" or "NOT YET: <issues>". Do not edit files.

Address this before completing your current task.

## Reviewer

**Round 3: all five fixes are applied, and the numbers in the text match `generated/results.tex`.**

1. **Format comparisons:** the new values match the generated file:
   - Prose then JSON: −4.5 pp, 90% CI [−7.9, −1.1], TOST p=0.352.
   - Attack trees: −5.3 pp, 90% CI [−8.4, −2.1], TOST p=0.621.

   Both agree with `explore_test.json`. The Discussion (lines 309–311) now says equivalence holds only for direct JSON with GPT-4.1-mini, and that English is ahead everywhere else. That is correct.
2. **Size-check wording:** line 267 now says "never raises recall at a fixed number of generations". It no longer conflicts with the size-matched ATT&CK gain.
3. **Abstract:** it now says "(exploratory test)" and "English's advantage is largely explained by volume". The abstract is about 229 words.
4. **Repository references:** no mentions of a "repository" or the "open harness" remain. Appendix B and the dual-use appendix (lines 375 and 384) now say "available from the authors on request". This is consistent.
5. **Conclusion:** line 352 now says "on a prose-then-JSON format for validity".

**Compile:** `main.pdf` has 14 pages. The Conclusion is on page 8 and References start on page 9. There is no "TBD" or "??" text, and `main.log` shows no undefined-reference warnings.

**Optional:** "The cross-lingual pool is never ahead" (line 309) refers to recall at a fixed number of generations, not size-matched recall. Adding "on recall" after "ahead" would remove any doubt. Not needed for submission.

AGREE: ready