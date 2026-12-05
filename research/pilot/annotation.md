# Independent reference annotation

Read only the three UTF-8 originals and this protocol. Before opening any packets or outputs, independently record one JSON array of unique [subject, relation, object] triples per document. Use lower-case noun phrases from the prose, omit articles, and preserve direction. Use the following closed relation vocabulary.

- located in connects a component to its zone.
- separated from connects two zones across an explicit trust boundary. For this symmetric relation use the zone mentioned first as subject, except in “X is in A, across a trust boundary from B”, where either ordering is semantically equivalent. Record both acceptable orderings in an alias note if needed. Count the boundary once.
- sends data to connects the sending component to the receiving component. Each explicitly described hop is one fact.
- stores connects a component to a named asset.
- owns and maintains connect a responsible team to its asset or component.

Split conjunctions and label only explicit assertions within this vocabulary. Record disputed interpretations alongside the relevant prose before unblinding. Commit the labels and record the commit identifier before inspecting packets or generated output. For scoring a symmetric boundary, lexical-sort its endpoints in both candidate and reference triples; use original packet tuples for exact citation checking.

The extractor receives only the selected model_inputs packet’s stable IDs and prose text. The packets directory holds scorer-only canonical triples. Where a source sentence asserts multiple facts, the input presents separate prose clauses with explicit subjects so withholding one clause also withholds its assertion. Originals, reference labels, filenames identifying the condition, and unselected cards stay outside its input. Freeze one response per fixture and packet, then apply both scoring paths to that response. Full/reduced comparisons also change available evidence; raw/checked comparisons hold that evidence fixed.
