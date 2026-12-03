use elt-bench, ade-bench, and spider as benchmarks

- [ ] evaluate claude-code with opus5.5 (max), codex with sol (max), mini-swe-agent with qwen4-max (xhigh), spider-agent

  - these model-agent pairs were chosen from terminal-bench leaderboards https://www.tbench.ai/ where a combination of the most popular agents in addition to ones that are open source so we can dive into agent architecture for comparison

  - can also consider gemini4 neon / carbon (xhigh) as a competitive model if run out of openrouter credits

elt-bench paper only evaluated spider-agent and swe-agent frameworks:

- apider-agent with a thinking model performed much better than the alternatives (although the models were quite only)

spider-2 paper only evaluated using spider-agent and 3 other outdated research agents (autoeval, reflexion, codeR):

- the best performane was on the most powerful thinking model of the time (o1 preview) in spider-agent

