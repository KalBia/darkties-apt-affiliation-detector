# DarkTies plan of work, 30.11.2026 to 25.01.2027

Deadline for handing in the repository and the publication: 25.01.2027.

## Where we are now (30.11.2026)

- Branch feasibility-tests-2026-11 has the feasibility tests, reproduction tooling, label tables and evaluation protocol v0 draft, but is not merged to main yet.
- Data: AZSecure archives recovered (12 forums, 671,585 posts), Conti leak obtained, CrimeBB request pending with Cambridge (noted in the publication draft, section 5.1).
- The publication draft pbad_draft_publication.pdf is only a skeleton: all sections are placeholders, both abstracts are stubs.
- The system itself (paper sections 4.1 to 4.5) and the final experiment runs (E2b, E3, E4, E5, E7) still need to be built and executed.

## Plan

### Week 1: 30.11 to 06.12

| Task | Responsible |
| --- | --- |
| Finish reviewing branch feasibility-tests-2026-11 and merge it into main | Kalina |
| Freeze the evaluation protocol as v1 on main and tag it protocol-v1, before any final experiment runs | Igor |
| Chase the Cambridge CrimeBB access reply and confirm AZSecure plus Conti data sets are final | Igor |
| Design and plan signals storing and unification for score calculations | Konrad | 


### Week 2: 07.12 to 13.12

| Task | Responsible |
| --- | --- |
| Build the final corpus and lock the label tables with checksums | Igor |
| Implement data ingestion and interaction graph construction, paper section 4.2 | Igor |
| Implement community detection and role inference, section 4.3, with unit tests | Kalina |
| Implement LLM textual signal extraction, section 4.4 | Konrad |
| Write Introduction and Problem Definition, sections 1 and 2 | Kalina |

### Week 3: 14.12 to 20.12

| Task | Responsible |
| --- | --- |
| Agree the rules for using LLMs on the data, following the note in docs/reproduction.md | all |
| Run E2a component-wise validation and fix the weak components | Igor |
| Implement the agentic affiliation scoring, section 4.5 | Konrad |
| Write Related Work, section 3, and Evaluation Methodology, section 5| Kalina |

### Week 4: 21.12 to 27.12, holiday buffer

| Task | Responsible |
| --- | --- |
| Bug fixes | Igor |
| Writing System Design sections 4.1 to 4.5 of the paper | Kalina |

### Week 5: 28.12 to 03.01, holiday buffer

| Task | Responsible |
| --- | --- |
| Prepare experiment configs and seeds | Konrad |
| Finish section 4 text and draft Limitations, Ethics Statement and Conclusion, sections 8 to 10 | Kalina |

### Week 6: 04.01 to 10.01

| Task | Responsible |
| --- | --- |
| Run E2b affiliation ranking and E4a baselines, tests of H1 and H3 | Igor |
| Run E4b ablations, test of H4 | Konrad |

### Week 7: 11.01 to 17.01

| Task | Responsible |
| --- | --- |
| Run E3 lead time, E5 cross-forum transfer | Igor |
| Run E6 robustness and E7 analyst adjudication | Konrad |
| Write Results section 6 and Discussion section 7 from the final numbers | Kalina |

### Week 8: 18.01 to 24.01

| Task | Responsible |
| --- | --- |
| Write the English abstract and the Polish streszczenie and assemble the full paper draft | Kalina |
| 21.01.2027: full paper draft ready and internal review by the whole team | all |
| 22.01 to 24.01.2027: fix review comments, supervisor review, formatting, final PDF and repository cleanup | all |

### Hand-in

| Task | Responsible |
| --- | --- |
| 25.01.2027: hand in the repository and the publication | all |

## Notes

- Weeks 4 and 5 are deliberately light because of the holidays (24.12 and 01.01); they act as buffer, not as slack to plan new work into.
- The protocol freeze in week 1 follows the rule written in docs/evaluation_protocol.md: v1 must be on main with tag protocol-v1 before anyone sees a final-run result.
- The CrimeBB reply from Cambridge is the main external dependency; if it does not arrive by mid-December, fall back to AZSecure only, which the feasibility tests already showed is workable.
- Igor is pre-filled where docs/evaluation_protocol.md names him as owner of data and labels, E2b and E6; fill in the rest of the Responsible column yourselves.
- Writing is spread across the weeks on purpose: sections 1 and 2 in week 2, sections 3 and 5 in week 3, section 4 in weeks 4 and 5, sections 8 to 10 drafted in week 5, sections 6 and 7 in week 7, abstracts in week 8.
