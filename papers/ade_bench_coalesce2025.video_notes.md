https://www.youtube.com/watch?v=cX2yvpqRTsA

<referenceTo>Ben Stancil</referenceTo>

Agentic analytics platforms that allow you to throw agents on top of structured data and answer questions, build dashboards, and do things like reporting financial data in near real time:

- Thoughtspot
- Julius (smaller company)
- "AI data analysts that can solve problems for you with data"
- Hex

Motivation: can we provide a benchmark around data so the labs will focus more attention on it 

- Gemini, Claude, GPT all advertise as being good for coding tasks, and their model cards report performance on coding benchmarks bc its a large use case that it can perform well on

Existing data benchmarks: 

- Spider (most popular) is mainly focused around text-to-sql:
  - ADE-bench borrowed from spider, and thinks the Spider has good datasets
  - text-to-sql focus: "here's a question, can you write a SQL query to answer it", which isn't the type of problem that ADE-bench tends to focus on

## Extensions

How are the agents that elt-bench and ade-bench benchmarks evaluated built? How do they differ, and do the papers provide any perspective on which agentic designs allowed certain agents to perform better or worse on the eval?

- can we find a video pr slides of the authors explaining elt-bench paper? 
- how well do smarter models vs weaker models perform on ade-bench and elt-bench? 
- can I reproduce the results of spider and swe-agent on elt-bench and ade-bench?
  - can we establish a performance range across different model capabilities and existing harnesses to beat?

What features do industry data-agent competitors like Hex, Julius, and Thoughtspot have that differ from swe-agent and spider agent?

What are the key 1-2 design characteristics that I want to try to implement 