# Writeups

Reports, slides and feedback for the course project in Stanford's [CS 329Z: Engineering AI Agents](https://cs329z.stanford.edu/).

| Milestone | PDFs | Feedback |
|---|---|---|
| Final report | [Paper](final_report/report/report.pdf) | [Feedback](#final-report-feedback) |
| Final demo | [Slides](final_report/demo/final_demo_slides.pdf) | |
| Midway report | [Report](midway_report/report.pdf), [appendix](midway_report/appendix.pdf), [demo slides](midway_report/demo/slides.pdf) | [Feedback](#midway-report-feedback) |
| Project proposal | [Proposal](project_proposal/Agentic_Data_Lake_Metadata_Discovery___project_proposal.pdf) | [Feedback](#project-proposal-feedback) |

## Feedback

Course feedback, quoted as received.

### Final report feedback

> As I understand, the report puts forth 104 "data hygiene" tasks, where agents have to check where the query results vs. a table's documentation drifts. The setup is quite rigorous. No answer key viewing until run finishes, and verification is done separately. Very neat use case, and nicely done!
>
> One thing that stood out to me - Codex's gap in scoring seems like it's more about the grader rather than Codex? The grader can't rerun the multi-line commands, and the grader uses steward's evidence format. Generally, the points off are due to the results still being rather early. The blind review wasn't run + unreviewed findings count as failures. I think there could be more clean up that would solidify the main results, along with the fact that the grading is built around the steward's evidence format, which might be a bit unfair to codex. Generally, I think the paper uses a lot of jargon and is quite information dense. Very interesting work, but towards being a complete research paper, I'd suggest simplifying the language + terminology and doing more runs + ablations to solidify main results. Other than that, nicely done!

### Midway report feedback

> Nicely done! I will structure my feedback as a brief summary + suggestions, to help you see if your content is being understood properly, and things to consider for final project.
>
> Summary: The catalog steward agent keeps information for a catalog synced with a database. The steward gathers info and presents it to a model that then makes a structured plan (as an alternative to simply letting hte model roam). The steard finds real problems but also raises false alarms. Performance is slightly worse than codex on 10 handwritten examples.
>
> Suggestions: Great work! First, I'd encourage testing on bigger, more realistic projects. The current setup is a bit small, which 3 tables + 1 project. Could you do a real world dbt project that would really stress test these tools? And then, for the answer key, it seems the student knows which system flagged the information. If true, then is it possible it'd favor the steward?

### Project proposal feedback

> I think this project sounds cool, but I would spend a little bit more time on the motivation ... right now it comes across as you just want to answer one of three somewhat specific questions. I think in reality you are arguing that recommending the right data hygiene is challenging and involves many disparate workflows, but this didn't come across on first read.
>
> I also wanted to call out that your evaluation sweep is quite ambitious so you may want to prune some models and harnesses. Still I think running many combinations and running (FAIRLY) with and without your tools is a good idea, and the general harnesses without the tools will be a good baseline.
>
> Think about what are the 1-2 really AMAZING things you want from this project! Then you can think go what eval would really capture this.
