# Calypso

A voice-controlled assistant, built on [Moonshine Voice](https://github.com/moonshine-ai/moonshine) and [TypeSafe's Jev](https://docs.typesafe.ai/).

Most voice assistants guess you've finished talking when you pause, so they act on half a sentence when you stop to think. Calypso waits until you've *really* finished: Jev judges whether what you've said so far is a finished sentence. Then she runs the command that does what you asked for.

Speech recognition and her voice run on your machine. Once she is awake, Jev judges your transcribed requests against the command descriptions. On follow-up turns it receives the current question and your answer so far.

## Run it

```bash
export TYPESAFE_API_KEY=...   # from https://console.typesafe.ai/keys
uv sync
uv run calypso-cli assistant
```

The first run downloads about 550 MB of speech models; after that, speech works offline. On macOS, allow your terminal to use the microphone when asked.

To see what she makes of what you say, run `uv run calypso-cli --debug assistant`. She then plays a "got it" tone whenever she has understood you, and a "didn't get that" tone when she hasn't. The log shows Jev’s completion and cancellation scores, plus the best matching description for an opening request.

Her commands are Python scripts in [commands/](commands/), and most of them work on macOS, Linux and Windows. Spotify (through the `spotify_cli` inside Spotify.app) and Reminders are macOS-only so far. On Linux, the clipboard needs `xclip`, `xsel` or `wl-clipboard`. If macOS asks for access on first use, screenshot capture and Reminders automation have separate controls in System Settings → Privacy & Security. [Screen recording permissions](https://support.apple.com/guide/mac-help/mchld6aa7d23/mac) · [Automation permissions](https://support.apple.com/guide/mac-help/mchl108e1718/mac)

Agent commands also need [Claude Code](https://claude.com/claude-code), signed in, as `claude` on your PATH.

## Terminal voice monitor

Try the 14-second demo in a terminal. It replays a scripted clipboard conversation with two recorded synthetic voices. It works without a microphone, model downloads, or an API key. Add `--silent` for a quiet viewing.

```bash
uv run voice_demo.py
```

Use the live monitor with Calypso’s commands or an agent voice chat.

```bash
uv run calypso-cli assistant       # Wake Calypso and use your configured commands
uv run voice_chat.py --agent codex # Talk to an installed Codex, Claude, or Copilot agent
```

The cyan **YOU** trace follows the microphone. The amber **VOICE OUT** trace follows the samples sent to the speaker. Both scroll across the same six seconds, with the newest sound at the right. Captions show what Calypso heard and said, and the status shows when she's listening, thinking, or speaking. A quiet microphone or a pause in playback leaves a flat trace.

The assistant uses a single full-screen widget in an interactive Unicode terminal. In **Standby**, Calypso still transcribes speech and shows it in light grey beneath the microphone waveform. When the wake phrase opens a conversation, the user caption turns cyan, including partial sentences. It returns to grey when the conversation ends.

`--debug` always uses plain text, even if you request a visualizer. Add `--no-visualizer` to either live command for the plain transcript without debugging. For standalone speech or dictation, use `calypso-cli say --visualizer "Hello"` or `calypso-cli transcribe --visualizer`. Their display uses stderr so you can still pipe the transcript to a file.

## Set her up

Her settings are under `[assistant]` in [calypso.toml](calypso.toml): edit them there. The comments at the top of the file say what each one is. After a change, check the file:

```bash
uv run calypso-cli doctor
```

The doctor stops at the first error, just as she does when she starts. Then it looks for what would only go wrong once she runs:

- a `run` program that isn't there
- a `$name` that nothing fills in
- a voice in another language than yours
- no `claude` command for agent commands
- no `TYPESAFE_API_KEY`

It exits 0 if it finds nothing.

To keep another setup, put it in another file and pass it to any subcommand with `--config`. The programs she runs, including `calypso-cli say` and her agents, then use the same file.

```bash
uv run calypso-cli --config work.toml doctor
uv run calypso-cli --config work.toml assistant
```

She works well only in English so far. Another language means more than changing `user_language` and her voice: the `_like` examples, her `_say` phrases, and your command descriptions and prompts need rewriting too.

**Exact, or by meaning.** Keys ending in `_like` are matched by meaning, so anything you say that means the same counts. Jev matches most of them, and Moonshine matches the wake-up phrase. Keys ending in `_say` are what she says. Every other value is said, run or passed exactly as written.

| Setting | What it is | Default |
| --- | --- | --- |
| `user_name` | Your name, optional | none |
| `user_language` | The language you speak, which she listens in | `en` |
| `assistant_name` | Her name | `Calypso` |
| `assistant_voice` | Her voice, one of Moonshine's kokoro voices. It also sets the language she speaks: `kokoro_b…` voices speak British English, `kokoro_a…` American English; `f` is female, `m` male | `kokoro_bf_isabella` |
| `wakeup_like` | What you say to wake her up, such as "Wake up $assistant_name" | `$assistant_name` |
| `quit_like` | Examples of what you say to call a request off, in your language. Jev recognizes anything that means the same | `["nah, forget it", "leave it be", "better don't do anything"]` |
| `restart_like` | Examples in your language for restarting the whole conversation or rephrasing the current answer. Jev recognizes similar requests and chooses the scope from your words. | `["start over", "let's begin from the beginning", "let me say that again", "let me rephrase that"]` |
| `auth_code_like` | The code that commands with `auth_required` ask for. See [Ask for the code](#ask-for-the-code) | none |
| `wakeup_ack_say` | What she answers when woken, such as "How can I help, $user_name?" | `["Yes?"]` |
| `nudge_say` | What she says when you go quiet mid-sentence, such as "So, $user_name...?" | `["And...?"]` |
| `goodbye_say` | What she says when she stops waiting for the rest | `["Ok, call me if you need something else."]` |
| `quit_ack_say` | What she says when you call it off | `["Sure! We'll leave it here."]` |
| `dont_know_say` | What she says when no command does what you asked, before she listens for another try | `["I don't know how to do that, let's try again. I've heard: $speech"]` |
| `ask_again_say` | What she asks when the accumulated transcript is unintelligible | `["I don't get it, could you say it again?"]` |
| `restart_ack_say` | What she says before returning to the opening request | `["Let's start the whole conversation over."]` |
| `rephrase_ack_say` | What she says before repeating the current question | `["Let's try just this question again."]` |
| `auth_code_request_say` | What she asks when a command needs the authorization code | `["What's the authorization code?"]` |
| `auth_code_rejected_say` | What she says when the code doesn't match. `$speech` is what she heard | `["Sorry, that's not the code."]` |

Give her several phrases for a response and she picks one at random. In spoken text, `$user_name` and `$assistant_name` stand for the configured names. Use `${user_name}` when letters follow immediately afterward.

In `nudge_say`, `goodbye_say`, `quit_ack_say`, `dont_know_say`, `auth_code_rejected_say`, and the recovery phrases, `$speech` holds what you have said on the current turn. In `wakeup_ack_say` it is empty.

Uncommon names are often misheard, and a wake-up phrase she doesn't recognize leaves her deaf to you. While she waits for it, the voice monitor shows what she hears in grey, so you can see whether she gets it.

## Talk to her

1. Say her wake-up phrase, **"Calypso"** unless you've changed it. She replies "Yes?", or one of the answers you gave her.
2. Ask in your own words. Try one of the requests below.
3. Answer any follow-up question. For a web search, she asks for the exact words to send to Google.

| Try saying | What Calypso does |
| --- | --- |
| “Could you look something up for me?” | Asks for your query and opens Google in your browser. |
| “Play some music on Spotify.” | Starts Spotify playback. |
| “Show me my downloads.” | Opens your Downloads folder in Finder. |
| “Take a screenshot.” | Saves a PNG of the main display to your Desktop. |
| “I want to dictate something to the clipboard.” | Asks what to copy. Press ⌘V to paste your answer. |
| “Add something to my to-do list.” | Asks for the task and adds it to your default Reminders list without a due date. |
| “Keep my Mac awake for an hour.” | Keeps the Mac and its display awake during inactivity for 60 minutes. Calypso can take other requests during that hour. |

> **You** — Calypso.
>
> **Calypso** — Yes?
>
> **You** — Search on the internet.
>
> **Calypso** — What do you want me to search for?
>
> **You** — I’d like to… to… find nice spots for a vacation!
>
> **Calypso** — A second...

She opens Google with the complete answer as Moonshine transcribed it, including hesitations and corrections that appeared in the transcript. She then listens for her wake-up phrase again.

After four seconds without a first word, she repeats her question once. If you pause partway through a sentence, she says your configured `nudge_say`. When you continue, Jev judges the whole sentence again. After seven more seconds of silence, she says goodbye and drops the conversation.

You can call it off in your own words (“nah, forget it”) or use Moonshine’s “cancel”. If no command does what you asked, she says `dont_know_say` and listens for another try, with no wake-up phrase. If you go quiet instead, she nudges you, then says goodbye.

Say **“start over”** to return to the opening request. Calypso announces the restart and listens for a new command. Say **“let me say that again”** to retry just the current question. She tells you which part is restarting, repeats the question, and keeps the answers you already gave to earlier questions.

When two or more fragments come through garbled, Calypso clears the current answer and asks you to repeat it. This works both when choosing a command and when answering one. To give her a choice of recovery prompts, set `ask_again_say = ["I don't get it, could you say it again?", "I missed that. Could you repeat it?"]` under `[assistant]`. Standalone `calypso-cli transcribe` uses the same recovery.

## Teach her something new

Each `[[commands]]` entry in [calypso.toml](calypso.toml) has a `description_like` and a nonempty `steps` list. Describe what the command does so Jev can recognize when someone asks for it.

| Step | What happens |
| --- | --- |
| `ask` with `save_as` | Speak a question and wait for a finished answer. Its name is available immediately to every following step. |
| `say` | Speak the text with the available variables filled in. |
| `continue_like` with `save_as`, and optionally `say_if_yes` and `say_if_no` | Ask whether to go on, and save the answer. If Jev judges that it means yes, she says `say_if_yes` and goes on. If not, she says `say_if_no` and the command ends there. |
| `run` | Run a program with its arguments, such as `commands/web_search.py $query`. Calypso mutes her microphone while it runs, and continues on success. A failure is reported in the terminal and ends the command. |
| `run_agent` with `save_as`, and optionally `status_as` | In [agent commands](#hand-it-to-an-agent) only: hand the text to an AI agent and save its report. |

A `run` line has no shell, so it works the same on macOS, Linux and Windows:

- The line is split into arguments, then `$names` are filled into each one. Your answer is always one argument, whatever it says, and is never run as code.
- Quotes group words into one argument, as in a shell: `commands/reminders.py "Call $who"`.
- Environment variables such as `$HOME` work too.
- A program in Calypso's folder, such as `commands/web_search.py`, runs from there, and a `.py` program runs on her Python.
- Pipes, `&&`, redirection and `&` don't work in a `run` line: put those in a script in [commands/](commands/).
- On Windows too, write paths with `/`.

The search command asks for a query, then opens the result in your browser.

```toml
[[commands]]
description_like = "Look up information on the public web when the user asks to Google something, look something up, or start a search."
steps = [
    { ask = "What do you want me to search for?", save_as = "query" },
    { say = "A second..." },
    { run = "commands/web_search.py $query" },
]
```

You can ask several questions in a row. Here, an answer of “Menorca” makes the next question “When would you like to visit Menorca?” The reminder includes all three answers.

```toml
[[commands]]
description_like = "Save an idea for a trip I want to take."
steps = [
    { ask = "Where would you like to go?", save_as = "destination" },
    { ask = "When would you like to visit $destination?", save_as = "dates" },
    { ask = "What would you like to do there?", save_as = "activities" },
    { continue_like = "Shall I add a trip to $destination to your reminders?", save_as = "ok", say_if_no = "$goodbye_say" },
    { run = 'commands/reminders.py "Trip to $destination, $dates: $activities"' },
    { say = "I've saved your trip idea." },
]
```

Choose a unique `save_as` name starting with a lowercase letter, followed by lowercase letters, digits, or underscores. The names `speech`, `user_name`, and `assistant_name` are reserved, and so are the names of her phrases. Throughout a command, `$speech` holds the opening request. In what she says, `$goodbye_say` or any other phrase name says one of those phrases. Programs also receive the answers as environment variables. Saved answers expire at the end of the command.

### Ask for the code

Add `auth_required = true` to a command, and she asks for your authorization code before anything else. If what you answer doesn't match `auth_code_like`, she says `auth_code_rejected_say` and does nothing.

Jev compares the two by meaning, as speech recognition writes things down its own way: "Tango Delta 660" matches "Tango Delta six six zero". Radio words, like the NATO alphabet and digits, work best, because speech recognition writes them down reliably. Ordinary phrases tend to come back reworded.

A code must match at 80%, a stricter threshold than Jev's other judgments. Run with `--debug` to see its score.

Two things to keep in mind:

- She says the code aloud, so anyone nearby hears it.
- [calypso.toml](calypso.toml) is a plain text file. Pick your own code, and keep it out of anything you share.

### The commands folder

Calypso and her agents run the scripts in [commands/](commands/). Each one answers `--help`:

```bash
uv run commands/web_search.py --help
```

Most of them work on every platform, using Python packages such as `pyperclip` and `wakepy`. A command that needs a different implementation per platform is a small proxy instead, such as [commands/reminders.py](commands/reminders.py). It runs `commands/<platform>/<name>.*`, the one for `macos`, `linux` or `windows`, so whoever calls it needn't know how each platform does it.

To support another platform, add an executable with the same name, such as `commands/linux/reminders.sh`.

### Hand it to an agent

An `[[agent_commands]]` entry hands a task to an AI agent, [Claude Code](https://claude.com/claude-code). It has a `description_like` and `steps`, like a command, plus a `model` and a `prompt`. The model is `haiku`, `sonnet` or `opus`, and Claude Code runs the latest of each. Both are available to its steps as `$model` and `$prompt`. An optional `effort` sets how hard the agent thinks: `low`, `medium`, `high`, `xhigh` or `max`, as in `claude --effort`, and `high` unless you set another. An optional `agent_voice`, `kokoro_bm_lewis` unless you set another, is the voice the agent asks you things in. The prompt is filled in with the answers so far and environment variables.

```toml
[[agent_commands]]
auth_required = true
description_like = "Find files on this computer about a topic, and say where they are and what they're about."
model = "haiku"
effort = "high"
agent_voice = "kokoro_bm_lewis"
prompt = "Look in my Documents and Desktop folders for files about: $topic. Tell me where the best matches are."
steps = [
    { ask = "What should I look for?", save_as = "topic" },
    { continue_like = "Shall I have an agent look for $topic?", save_as = "go_ahead", say_if_yes = "On it.", say_if_no = "$goodbye_say" },
    { run_agent = "$prompt", save_as = "report", status_as = "status" },
    { say = "$report" },
]
```

How a `run_agent` step runs:

1. She hands the step's text to [commands/agents.py](commands/agents.py), which runs Claude Code headless in your home folder.
2. The agent's report, a sentence or two to read aloud, goes under `save_as`.
3. `status_as` gets `done`, `not done` or `failed`.
4. She goes on with the next steps either way, so they can tell you how it went.

Her microphone is muted while the agent works.

**What the agent may do.** Your own Claude Code settings decide: the tools that your permission rules allow run, and anything else is denied. Nobody is there to approve a prompt, and nothing bypasses one (`--permission-mode dontAsk`). Reading and searching files needs no approval. To let her agents change things, add allow rules to your [Claude Code settings](https://code.claude.com/docs/en/settings#permission-settings), such as `"Bash(mkdir *)"`.

**It can ask you things.** The agent may run `calypso-cli transcribe "question"` and `calypso-cli say "text"`, which nothing else allows it. This lets it ask you something, with her settings, and get your answer. It speaks in `agent_voice`, so you can tell it from her.

If you've turned on Claude Code's sandbox, it may block the microphone or Jev for those commands. If so, add `calypso-cli` to `sandbox.excludedCommands`.

You can also run agents.py yourself. It prints the report and exits like grep: 0 if the task is done, 1 if it isn't, and 2 if the agent failed. Without `--voice`, the agent speaks in her voice, and without `--effort` it thinks with `high`.

```bash
uv run commands/agents.py --model haiku --prompt "How many files are on my Desktop?"
```

### Standalone speech and dictation

`uv sync` installs `calypso-cli`, so commands can talk to you and listen to you, with her settings from her config file:

```bash
calypso-cli say "Hello world"                            # say a text with her voice
echo "Hello world" | calypso-cli say                     # ...or what comes in on stdin
calypso-cli transcribe "What should I write down?"       # say the prompt, listen, print what you said
```

`transcribe` needs no wake-up phrase. It listens until you've finished your sentence, the way she does: if you pause mid-sentence, she nudges you ("And...?") and waits for the rest. It prints the sentence to stdout and exits 0. If you call it off, or go quiet, it prints nothing and exits 1, so `&&` stops there. Everything else, like what she hears and says, goes to stderr.

In a command Calypso runs, `$speech` in what `say` or `transcribe` says is your request, even inside single quotes: `calypso-cli say 'You asked: $speech'`.

A prompt helps Jev judge a short answer. For example, “milk and eggs” is a finished answer to “What should I write down?”.

Outside Calypso, run it with `uv run calypso-cli ...`. Add `--debug` (`calypso-cli --debug transcribe`) to see Jev's judgments.

## How it works

The assistant is in [main.py](main.py), built on Moonshine's `AgentFlow`, and its command line in [cli.py](cli.py). Loading and checking her config file, and the doctor, are in [config.py](config.py).

- `listen_for(WAKEUP, converse)` starts the `converse` flow when her wake-up phrase is heard. Like Moonshine's other phrase matching, this goes by meaning, so it needn't be word for word.
- `converse` answers with one of the `wakeup_ack_say` phrases. After each pause, `listen` sends Jev one request containing the latest fragment and the current turn's transcript. A `Choice` recognizes requests to restart the conversation or rephrase one answer. Separate yes/no judgments check completion, quitting, and the fit of each command on the opening turn.
- From the second fragment, Jev also judges whether the latest words are intelligible on their own or together with the earlier words. Below 30%, she says `ask_again_say`. Each retry starts with an empty buffer and a fresh silence timer.
- Each `ask` uses the same `listen` as the opening request, with a Jev judgment for dictation. The active Moonshine `Dialog` speaks every prompt and receives every reply using the same microphone and voice.
- The authorization code and `continue_like` answers use the same `listen`, then one more yes/no judgment from Jev each: `AUTH_CODE` and `GOES_ON`.
- `run` steps go through `program()`, which splits the line and fills in each argument, with no shell. `run_agent` steps go through `hand_over()`, which runs [commands/agents.py](commands/agents.py) and maps its exit status to `done`, `not done` or `failed`.
- While the dialog waits for a fragment, `Patience` times the silence. Speaking, finishing the turn, or abandoning it clears its timer.
- She listens with a `MicTranscriber` in `user_language`, and speaks with a `TextToSpeech` with `assistant_voice`. `config.language_of()` finds the language that voice speaks in Moonshine's voice catalog.

The timings and Jev's thresholds are constants at the top of [main.py](main.py). The question that matches commands, and the 0.6 threshold, come from calypso-fmr, where they were tuned on labelled requests.

## Next steps

- An LLM for requests no command does, where `converse` finds no command.
