# cairn-auth worker

Turns on **Continue with GitHub** for a Cairn site on GitHub Pages. Without it, people can still
sign in by pasting a personal access token.

It relays two GitHub requests that browsers aren't allowed to make directly (GitHub's OAuth
device flow has no CORS). It holds **no secret**: the device flow only needs a public Client ID.
It stores nothing and logs nothing. It does see the token in the one response it relays back to
the browser, so only deploy it on an account you control.

**Live for juw12.github.io:** `https://cairn-auth.juwenmondial.workers.dev`, using the "Cairn" OAuth App
(Client ID `Ov23liZGOkKszTJypcel`, set in `wrangler.toml`). Redeploy with `npx wrangler deploy` from this folder.

## Setup (about 10 minutes, free)

1. **GitHub OAuth App**: github.com → Settings → Developer settings → OAuth Apps → New OAuth App.
   - Application name: `Cairn`
   - Homepage URL: your site, e.g. `https://juw12.github.io/cairn/`
   - Authorization callback URL: the same URL (unused by the device flow, but required)
   - After creating it, tick **Enable Device Flow** and save. Copy the **Client ID**.
   - Do **not** generate a client secret; it isn't needed.
2. **Cloudflare Worker**: dash.cloudflare.com → Workers & Pages → Create → Worker → name it
   `cairn-auth` → Deploy → Edit code. Replace the code with `worker/cairn-auth.js` and deploy.
   (Or, with Node installed: `npx wrangler deploy` from this folder.)
3. **Variables** (Worker → Settings → Variables and secrets):
   - `GITHUB_CLIENT_ID` = the Client ID from step 1
   - `ALLOWED_ORIGINS` = `https://juw12.github.io` (comma-separate more, e.g. `http://127.0.0.1:4777`)
4. **Point Cairn at it**: in `docs/index.html` set
   `<meta name="cairn-auth" content="https://cairn-auth.<your-subdomain>.workers.dev">` and push.

## What it accepts

| Request | Relayed to | Notes |
|---|---|---|
| `POST /device/code` | `github.com/login/device/code` | `client_id` and `scope=public_repo` are set by the Worker |
| `POST /oauth/access_token` | `github.com/login/oauth/access_token` | only `device_code` comes from the browser |
| anything else | nothing | 404; unknown origins get 403 |

Tested by `tests/test_worker.py` (runs the module in a real browser against a fake GitHub).

---

# cairn-telegram worker

A Telegram bot of your own that reports Cairn's status from every computer that shares the brain: one
short report a day, and on `/status` in between.

The report is a picture with a few lines under it and buttons. The overview shows each computer (on or
quiet, processor, memory, its sessions today), the day in four figures and the session time of the last
seven days. A button opens one computer (load, power, network, the app, the brain's sync, the watcher,
time at the keyboard by hour), the day (how the sessions stand, checks, tasks, GitHub Actions minutes,
what is live), or one of three lists: **Live** (each session that runs, on which computer, since when,
how far), **Tasks** (the ones in progress, then the ones to do) and **Handoffs** (what waits between
the computers). The pressed view takes the place of the one shown, so the chat does not fill up.
**Refresh** draws it again. `/live`, `/tasks` and `/handoffs` open the lists as commands.

Under the overview the report names what is still open: the tasks in progress and to do (as many as fit
under a picture, the rest counted), and the questions that wait for a press on a button. That daily
report is the one reminder: an open task or an unanswered question sends nothing by itself, however
long it stays open. Close the task or press the button and it is gone from the next report.

When something new needs a look (the watcher stopped, the brain is not on GitHub, a check failed) the
bot says so by itself, once: not again for 12 hours, six messages a day at most, and not at all after
`/alerts off`. A problem with another figure in it ("processor 88% busy", then 87%) is the same problem.

## Ask and tell

The chat can ask a computer and tell it what to do:

| In the chat | What happens |
|---|---|
| a question in plain words, or `/ask what did I ship today` | the AI app of a computer that is on (OpenCode) answers from the brain, in its read-only mode: it can read and search, and cannot write a file |
| an order in plain words (`pull the repos and say what changed`), or `/do ...` | the bot asks back with a **Run on ...** button; after the press that computer's AI app carries it out and says what it did. Plain words that begin like an order (pull, run, restart, fix, update ...; not when they end in a question mark) are offered this way, with **Only answer** beside Run for when it was a question after all |
| `/run`, or **Run a command** under a report | one button for each command listed on a computer that is on; a press starts it and its last lines come back |
| `mac ...`, `/ask asus ...`, `/do mac ...` | a computer's short name first picks the computer |

The bot answers at once ("Asked Mac. Its answer comes here"), changes that line when the computer
starts ("Mac is on it since 21:12"), and sends the answer as a reply to your message. A computer looks
for what waits once a minute. What no computer fetched within 30 minutes is dropped, and the chat is told.
Nothing has to be remembered: the views, **Run a command** and **Turn alerts off** are buttons (under a
report, under `/help`, under an alert), and a refusal carries a **Status** button.

A computer that is over the brain's load limit (`cairn vibe limit`) is given no question and no order,
as it starts no work another computer left for it; the chat is told why and which computer can take it
instead. A listed command still runs there.

**A computer takes nothing until its owner says so on that computer:**

```
cairn telegram allow ask          # questions
cairn telegram allow ask do       # and orders
cairn telegram allow none         # nothing again (the default)
cairn telegram action add sync -- git -C ~/notes pull     # a command /run may start; the chat sees its name only
cairn telegram action remove sync
```

This is the owner's switch because of what it means: whoever holds the paired Telegram chat can then
make that computer act. The Worker only keeps a request until the computer fetches it; it cannot make a
computer do anything the computer was not told to take, and a computer that was let in with a key of
its own can fetch only its own requests. An order runs with the same rules as work one computer leaves
for another (no mail to other people, no payments, nothing deleted or published unless the words say so).

**A computer can also say and ask.** A program or an agent working on a computer says one thing in
the chat (what it decided, what it finished), or asks a question with a button for each choice, so the
answer is one press and nothing is typed:

```
cairn telegram say "Parked 3 tasks you said to skip. 4 stay open."
cairn telegram ask "Send the reminder to the supplier?" --choice "Send it" --choice "Not yet" --id send-reminder
cairn telegram answer send-reminder        # prints the word on the button, or what you typed; exit 3 while there is no answer
cairn telegram ask "..." --choice Yes --choice No --wait 600     # or wait for the press, up to ten minutes
cairn telegram told send-reminder "Kept as a draft. Nothing was sent."   # one line under the question; it is closed
cairn telegram answers                     # the open questions and their answers
```

Every question gets one more button, **idk, you decide**: pressed, the one who asked goes by its own
judgement and says in the chat what it chose (`--no-idk` leaves the button out). The answer can be
changed in the chat until a computer closed the question with `told`. A question has up to six buttons
of 28 characters; twelve can be open at a time, and one nobody closed is forgotten after a week. The
computers say and ask forty times a day at most, all together, so a program that went wrong cannot
fill the chat. Anything that looks like a key is taken out of the words before they leave the computer.

What is said with `--quiet` does not ring, and the quiet words of one day share one message: the first
is sent, each further one is added to it. So the chat gets one message a day about finished work, not
one for every piece of it. Words said without `--quiet` ring and stay a message of their own.

**A question is always one press to answer** (build 137). A question that came without choices gets
Yes and No. `cairn telegram say` refuses words that end in a question mark and names `ask`, so no
question arrives as plain words with nothing to press. A choice can say what pressing it does:

```
cairn telegram ask "Send the reminder to the supplier now?" --choice "Send it now | the mail goes out today" --choice "Not yet | the draft stays, nothing is sent"
```

The chat then shows, under the question, `1 · Send it now: the mail goes out today` and
`2 · Not yet: the draft stays, nothing is sent`, and the buttons read `1 · Send it now` and
`2 · Not yet`. What a button does has up to 120 characters. A press is confirmed where the thumb is
("Got it: Send it now"), and the message then shows **You answered:** with the choice. The computer
still reads the plain word, "Send it now", without the number.

**An answer no button says can be typed** (build 138). Every open question has one more button, **Type
my answer**. Pressed, the question says "Type your answer and send it here", and the next message in
the chat is the answer, in your own words (for half an hour; a command such as /status is still a
command, and **Back to the buttons** undoes the press). A reply to the question's message answers it
too, without any press. The bot says "Got it: ..." and the question shows **You answered:** with your
words; Change my answer still works. The computer reads the words with `cairn telegram answer`, which
says on stderr that they were typed and are not one of the buttons, so a program does only what the
words clearly say. Up to 500 characters.

**What is said is laid out for a phone** (build 136). A long paragraph, said or asked, is sent with its
first sentence alone and in bold, each further sentence a line of its own, and the question it ends on
by itself. An answer written in Markdown is shown as what it meant: headings in bold, lists as lists, a
table as a list under its headings, code as code. The Worker does this (`arrange` in
`cairn-telegram.js`), so a program writes plain sentences and needs no layout of its own. Short words,
words that already have their lines, and what a listed command printed go as they came; nothing is
reworded or left out, and `cairn telegram answers` still gives the question as it was asked. If
Telegram cannot read the layout, the same words are sent again as they came.

What it does not do: a press starts nothing by itself. It waits on the Worker until the program that
asked reads it, so a question from a program that has ended is answered to nobody.

The bot lives on a Worker, not on a computer, for two reasons: office networks often block Telegram, and
a computer that is off cannot report that it is off. Each computer hands its own figures to the Worker
(when something changed, and at least every half hour); the Worker draws and sends. A computer that has
not reported for 75 minutes is shown as quiet, with since when: off, asleep or Cairn closed.

What leaves a computer: session titles, the titles of open tasks (in progress and to do, eight of
each at most, without what a title puts in brackets: a part number or an order number stays on the
computer) and of what waits between the computers, counts, times, its load and the state of the app; the answer to what the chat asked of it;
and the words of what a program on it says or asks in the chat.
No note bodies, log lines, file names or paths otherwise. The Worker's KV store keeps the latest figures of each computer
only, and sends them to the one chat you paired. Nothing is sent until you set a bot up.

**Live for juw12:** `https://cairn-telegram.juwenmondial.workers.dev` (config in `wrangler.telegram.toml`).
Redeploy with `npx wrangler deploy -c wrangler.telegram.toml` from this folder. A Worker put over an
older one writes the bot's profile and switches the buttons on by itself, at its next hourly run or
the first status it is handed; `cairn telegram profile` does it at once.

**The daily report by mail as well (optional).** Set two secrets and the report that goes to the chat
at the chosen hour is also mailed, once a day, with the same lines (no picture, no buttons):

```
npx wrangler secret put MAIL_URL -c wrangler.telegram.toml       # a relay that takes {secret, subject, html} and answers {ok}
npx wrangler secret put MAIL_SECRET -c wrangler.telegram.toml    # the word that relay asks for
```

The relay decides who gets the mail: the Worker sends no address, so use one that can write to your own
address only (a Google Apps Script web app that calls `MailApp.sendEmail` to its owner is enough). Only
the daily report is mailed: not a report asked for with `/send` or a button, not what a computer says
or asks. The day is marked before the mail leaves, so there is never a second one, and a mail that
fails costs the mail, never the report. Delete the two secrets and it stops.

## Setup (about 10 minutes, free)

1. **Worker**, from this folder with Node installed:

   ```
   npx wrangler kv namespace create cairn-telegram      # put the id it prints in wrangler.telegram.toml
   npx wrangler deploy -c wrangler.telegram.toml
   npx wrangler secret put CAIRN_KEY -c wrangler.telegram.toml    # any long random text; the first computer needs the same
   ```

2. **Tell the first computer where it is** (the key is stored encrypted for your Windows user in
   `~/.cairn/telegram.json`; on a Mac or Linux the file is readable by its owner only):

   ```
   cairn telegram setup --worker https://cairn-telegram.<your-subdomain>.workers.dev --key <CAIRN_KEY>
   ```

3. **Bot**: in Telegram, message `@BotFather`, send `/newbot` and copy the token it gives you. Then:

   ```
   cairn telegram setup <bot token>            # add --hour 8 for a morning report; the default is 21
   ```

   Open the `t.me` link it prints and press **Start**. The link pairs that one chat with the bot and
   works once. The token goes straight to the Worker and is never written on a computer. The Worker
   then writes the bot's profile: what it says about itself, its menu of commands, and the app's icon
   as its photo (a photo you gave it yourself is kept; its name is left as you chose it).

4. **Every other computer** of the same brain:

   ```
   cairn telegram join --worker https://cairn-telegram.<your-subdomain>.workers.dev
   ```

   It makes a key of its own and gives the Worker only that key's SHA-256, so `CAIRN_KEY` never has to
   travel. The bot asks in your chat: *"MacBook Pro 15,4" asks to report here too (code 4F2A). Add it?*
   Press **Add it** (the code is the one `cairn telegram status` shows on that computer), or run
   `cairn telegram add "MacBook Pro 15,4"` on the first computer. A computer that was let in can hand
   over its own status and nothing else.

Where the desktop app is open it hands the status over by itself. While it is closed, the watcher
that starts with the computer (`cairn vibe watch`) does it in its place, so the daily report is not
made of figures from the last time the app was open. That watcher starts itself again when Cairn was
updated, so it does not keep handing over the status of an older build. One pass from a timer
(`cairn vibe watch --once`, as on a Mac) hands it over too. Where none of these runs (a server),
have a scheduled task run `cairn telegram push` every few minutes: it is quiet, and does nothing
until a hand-over is due.

`cairn telegram show` prints this computer's status without sending anything, `cairn telegram send`
sends the report now, `cairn telegram status` says what is connected and which computers report,
`cairn telegram remove NAME` takes a computer out, `cairn telegram profile` writes the profile again
(and replaces the photo), `cairn telegram off` forgets the bot (on a joined computer: only stops that
computer).

## What it accepts

| Request | Who | Notes |
|---|---|---|
| `PUT /status` | a computer (`Authorization: Bearer CAIRN_KEY`, or its own key once let in) | `{machine, short, text, facts, hour, offset}`: its latest figures, replacing the ones before. Without `machine` (a Cairn from before): `{text, hour, offset}`, kept and sent as text as it always was |
| `POST /join` | a computer that wants in (no key) | `{machine, short, key}`, `key` the SHA-256 of the key it made. Asks the paired chat, three times a day at most; four computers can wait |
| `POST /computers` | the first computer | `{machine, allow}`: lets a waiting computer in, or takes one out |
| `POST /setup` | the first computer | `{token, code}`: checks the token with Telegram, points the bot's webhook at `/hook`, writes the profile |
| `POST /send` | the first computer | send the report now |
| `POST /profile` | the first computer | write the bot's profile again, photo included |
| `GET /picture?view=all\|day\|<computer>` | the first computer | the PNG that view would send |
| `GET /state` | a computer | bot name, paired or not, which computers report and since when, who is waiting. Never the token |
| `GET /jobs?machine=` | a computer | what the chat asked of it and it has not answered: `{jobs: [{id, kind, text, at}]}`. A computer with a key of its own gets its own only |
| `POST /jobs/taken`, `POST /jobs/done` | the computer that was asked | `{id}` it started; `{id, ok, text}` its answer, sent to the chat once |
| `POST /off` | the first computer | removes the webhook and deletes the token, the chat and every status |
| `POST /hook` | Telegram (secret header) | `/start <code>` pairs a chat; the commands, a question in plain words and the buttons answer the paired chat only |
| cron, hourly | Cloudflare | sends the day's report once the chosen hour has come; writes the profile when the Worker carries a newer one; drops what no computer fetched |
| anything else | nobody | 404; a wrong or missing key gets 403 |

Strangers who find the bot get no status: only the paired chat is answered, and a button pressed
anywhere else does nothing.

## The pictures

No font engine and no image library run on a Worker, and a free one has little processor time. So the
letters arrive drawn (`cairn-telegram-art.js`, written by `scripts/make_telegram_art.py` from the app's
own font, Geist) and each picture is a PNG with a palette, put together by hand. Measured on Cloudflare
with two computers: a picture costs about 12 to 20 ms of processor time, a request without one 1 to 4 ms.
A request that is cut off for processor time sends nothing, so every report and button press is marked
first: Telegram's (or the next hour's) second try finds the mark and answers in words with the same
buttons. A picture Telegram refuses falls back to words in the same request.

Tested by `tests/test_telegram.py` (runs the Worker in a real browser against a fake Telegram and a fake
KV store, and opens every picture it draws). `bun worker/transcript.mjs` prints a made-up evening with the
bot, what the chat sends and what it answers, to read a change as its user would.
