# Writing about Earshot: the blog series

The book (`docs/book/`) is for **you**: to understand everything.
The blogs are for **readers and recruiters**: one idea per post, a real number, real code.
Write each post *after* you've read its chapters. If you can write it simply, you've understood it.

## The series (5 posts, one a week)

| # | Title (a result + how) | The one idea | Real numbers to show | Book chapters |
|---|---|---|---|---|
| 1 | **I built a voice agent that replies in under a second, in Hindi and English** | The whole system and the story: from 2.1 s to 0.33–0.72 s | 2.13 s → 0.33–0.72 s first reply, "जी।" in ~0.40 s, barge-in | 1, 2, 16 |
| 2 | **Speak the first sentence first: streaming an LLM's reply into speech** | Don't wait for the whole answer; cut it into sentences as it streams (incl. Hindi ।) | splitter 14/16 under 20 random chunkings; 500 concurrent sessions, 0 errors (simulated model) | 4 |
| 3 | **When has the caller stopped talking? Endpointing and barge-in** | Voice activity detection, the 400 ms rule, starting STT early, cutting the agent off mid-sentence | 400 ms silence rule, STT starts at 200 ms, before/after table | 9, 10, 11 |
| 4 | **My agent scored 28/30, the keyword bot 2/10: testing a tool-calling agent** | Score the final state of the system, not the words; LLM-played customers; pass^3 | 28/30, pass^3 80%, keyword 2/10 on unseen wording, $0.089 for 30 calls | 6, 7, 8 |
| 5 | **Four open-source speech models on one GPU, and what it costs** | Self-hosting STT + TTS on Modal, routing by language, why Whisper was added for English | Whisper 88–119 ms, Kokoro/Maya first audio ~330 ms, cost per minute (**estimated**) | 12, 15 |

Publish #1 first (it's the one people share), then one a week. Post #4 is the one AI-engineering
interviewers like most: it shows you can prove an AI system works.

## Size of a post
- **1,200–2,000 words** (6–10 minute read). Shorter feels thin; longer, people stop.
- **1 diagram, 3–6 code snippets, 1 results table.**
- One idea per post. If you find a second idea, it's the next post.

## The shape of every post

```
1. Title          the result + how ("28/30 vs 2/10: testing a tool-calling agent")
2. Hook           2–3 sentences: the problem, with a number
3. The picture    one diagram of the flow
4. The naive way  what most people do, and why it fails (with a number)
5. My approach    the idea, then the code that does it, snippet by snippet
6. Results        a table of measured numbers (label anything simulated)
7. What broke     1–3 real bugs and the fix; readers love this part
8. What's next    honest limits + what you'd do with more time
9. Links          demo video, landing page, repo (if public)
```

## How to put code in a post

1. **Show the idea, not the file.** 5–25 lines per snippet. Cut the rest with `# ...`.
2. **Say what to look for before the code, and what it means after it.** Never two code blocks in a row.
3. **Show an input → output example.** It explains the code faster than the code does.
4. **Real code, lightly trimmed.** If you rename or simplify, say "simplified from `voice/sentences.py`".
5. **Link the full file** (public repo or a GitHub gist), so the post stays short.
6. **Numbers come from your runs only.** Simulated = say "simulated".

### Example: how a code section looks (for post 2)

> An LLM doesn't send its answer in one piece. It streams small pieces called tokens:
> `"Haan"`, `" ji"`, `","`, `" aapka"`, `" order"` … If we wait for all of them before speaking,
> the caller hears silence for the whole reply. Instead, we feed each piece into a splitter
> and speak a sentence **the moment it is complete**:
>
> ```python
> class SentenceSplitter:
>     def feed(self, piece: str) -> list[str]:
>         """Add text; return every sentence that is now complete."""
>         self.buf += piece
>         out = []
>         while True:
>             cut = self._boundary()          # where does a sentence end? None = not yet
>             if cut is None:
>                 break
>             sentence, self.buf = self.buf[:cut].strip(), self.buf[cut:]
>             if sentence:
>                 out.append(sentence)
>         return out
> ```
>
> The key line is `self._boundary()`. A full stop isn't always the end of a sentence:
> `"Rs. 250"` and `"2.5 km"` contain dots but don't end anything. So the splitter only cuts
> once it sees what comes *after* the dot, and it also knows the Hindi full stop `।`.
>
> ```
> tokens in:   "Haan" " ji" "," " aapka" " order" " 10" " minute" " mein" " aa" " jayega" "." " Kuch" ...
> speak now:   "Haan ji, aapka order 10 minute mein aa jayega."
> then:        "Kuch aur chahiye?"
> ```
>
> I tested it on 16 hand-written cases, each split into random chunks 20 times: 14 of 16 were
> right under every chunking. The 2 failures are hard on purpose, and I kept them in the test.

Notice: the problem first, then the code, then the one line that matters, then an example, then a real number.

## Where to publish
- **Your own blog** (e.g. Hashnode with your domain, or a `/blog` on the Earshot site): you own it.
- **Cross-post** to dev.to and Medium with the "canonical URL" set to your blog, so search engines credit you.
- **LinkedIn**: a short post (5–8 lines + the diagram or a 20 s clip) linking to the blog. This is where recruiters see it.
- Post #1 can also go to Hacker News as "Show HN" once the demo is easy to try.

## Before you hit publish
- [ ] Every number is from a real run (simulated ones are labelled)
- [ ] No keys, tokens, customer data or private URLs in code or screenshots
- [ ] Each code block has a sentence before and after it
- [ ] Someone else (or I) read it once
