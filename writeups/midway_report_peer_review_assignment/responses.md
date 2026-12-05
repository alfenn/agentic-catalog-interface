> Q1.1 Assigned demo URL
> 
> 0 Points
> 
> Gading comment:
> 
> Paste the full URL of your assigned demo from the peer review spreadsheet.

https://www.youtube.com/watch?v=3IOMxKhOk90



> Q1.2 Project explanation
> 
> 1 Point
> 
> Grading comment:
> 
> How clearly did the presenter explain the problem they're trying to solve, how their system works, and the evaluation or demonstration of their work so far? Identify one specific thing they explained well and one point that needed more explanation or clarification.

The presenter clearly articulates that the goal is to see whether a harness that balances exploitation and exploration, together with agentic memory can help an LLM play games better. 

The presenter included good demonstrations of an evaluation, diving into ane othello example and a note that the model made to itself that the harness would save. 

I would have liked the presenter to expand more on how the "cards" memory system was actually implemented. 

> Q1.3 Insight into performance of the system
> 
> 1 Point
> 
> Grading comment:
> 
> Did the presenter(s) provide insight into their system design? Were decisions properly motivated? Explain one part of the presentation when the presenter highlighted an insight that helped you understand their specific approach.

The presenter explained that the motivation behind what they built was essentially trying to improve an LLM's ability to recursively self-improve at gameplaying by saving notes attached to various game states so it can more efficiently learn policies and strike a better balance between exploring vs exploiting. This seems properly motivated, as the model's chain of thought is likely going to be similar for a similar model across similar game states, so it seems plausible that knowing the game outcome plus the model's self-note at that point in time can help it learn to not make similar mistakes in the future. 

> Q1.4 Evaluation quality
> 
> 1 Point
> 
> Grading comment:
> 
> Were the evaluations of the system well-motivated? Were they designed using principles from the course about proper evaluation setups for agents? If the presenter did not present many evaluations in this demo, were the demos thoughtfully targeted at key contributions of their system?

The system evaluation included showcasing game results across various moves that a model made over various attempts. This seems like an appropriate evaluation since the game's end state was evaluated, which satisfies both task validity and outcome validity — the win rate of an agent is a fair measure of whether the agent's game-playing ability is improving, and an agent must be capable of actually playing the game for it to reach an end game state that is scored.

> Q1.5 Presentation quality
>
> 1 Point
> 
> Grading comment:
> 
> Comment on the organization, pacing, and clarity of the audio and visuals. How clearly did the video show the system and what it can do?

The pacing was appropriate, and I felt like the presenter did a good job walking the viewer through the project's motivations, intuitions, and an illustartive example. 

> Q1.6 Overall feedback and follow-up
> 
> 1 Point
> 
> Grading comment:
> 
> What was the strongest part of the video? Suggest one concrete improvement and pose one substantive question or follow-up experiment inspired by the presentation.

The strongest part of the video was walking through the example together with highlighting the model's note that was saved to memory. 

One follow-up experiment that I'd like to see would be how this compares against a vanilla non-LLM RL game-playing system.