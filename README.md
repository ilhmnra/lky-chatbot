# What Would Lee Kuan Yew Do?

An English-language historical simulation that answers in the first person and gives readers dated sources to check. Each answer is labeled **Historical reconstruction**, **Interpretation**, or **Insufficient evidence**. Source notes show original quotations and distinguish them from generated prose.

## Review the submission

- [Recorded chats and source links](docs/chat-examples.md)
- [Answer audit](docs/evaluation.md) and [final live run](https://github.com/ilhmnra/lky-chatbot/actions/runs/47614276255)
- [Retrieval results](results/retrieval.json) and [the benchmark questions](data/evaluation.json)
- [Source catalog](data/sources.json) and [the actual system prompt](prompts/chat-system.txt)
- [Architecture and evaluation methodology](docs/architecture.md)

## Run the local chat

Use Python 3.14. The browser app runs on loopback and can replay the recorded examples without an API key.

~~~shell
git clone https://github.com/ilhmnra/lky-chatbot.git
cd lky-chatbot
python -m lky_chat.serve
~~~

Open [the local chat](http://127.0.0.1:8765). For new questions, install the embedding dependency and start the server with a hidden credential prompt. You can also supply your existing `GEMINI_API_KEY` in the process environment.

~~~shell
python -m pip install -r requirements.txt
python -m lky_chat.serve --ask-key
~~~

The first live start downloads the BGE embedding model. All passages are indexed locally. Gemini receives the current question, up to two earlier questions, and the five retrieved source records. Conversation state lives in the open browser page.

The default model is Gemini 3.1 Flash-Lite. It completed the 16-case run on the free tier after Gemini 3.6 Flash encountered timeouts and rate limits. The small evidence pack and structured response suit a low-latency model. [Gemini model documentation](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite)

## Reproduce the checks

~~~shell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m lky_chat.evaluate retrieval --output .runs/retrieval.json
~~~

The retrieval benchmark needs no Gemini key. To regenerate the model answers, set `GEMINI_API_KEY` in the process environment and run the command below. Repository maintainers can also use the manual **Live Gemini evaluation** workflow with the same name as a repository secret.

~~~shell
python -m lky_chat.evaluate live --output .runs/live-evaluation.json
~~~

## Scope

The 13-record corpus uses short quotations and source notes from speeches, interviews, memoir excerpts and an authored article. The included examples cover separation, bilingualism, and how an archival principle might apply to a modern dilemma. Coverage reflects those curated sources. The work is a historical simulation for the assessment and has no affiliation with Lee Kuan Yew or his estate.
