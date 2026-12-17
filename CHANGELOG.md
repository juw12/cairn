# Changelog

Every build of Cairn, newest first. Written from `docs/versions.json` by `scripts/make_changelog.py`;
the app shows the same list under Version history.

## Build 141 (2026-12-17): Cloudflare Observability daily usage

- Vibe shows daily ingestion beside GitHub minutes. Home warns from 80%. The meter stops showing old totals at midnight UTC.

## Build 140 (2026-12-12): Show the local memory switch and Circle forms

- The computer now shows Use AI memory and the forms to open or start a Circle. Build 139 had the tools but the page missed the local settings. Paired phones keep the same limits ([#149](https://github.com/juw12/cairn/pull/149))

## Build 139 (2026-12-12): AI memory, private Circles and a quieter workspace

- Chat → Memory shows saved facts. Opt in to recall recent facts and save decisions from Cairn Chat, or connect a compatible assistant to that folder ([#148](https://github.com/juw12/cairn/pull/148))
- People → Circles on desktop opens a private GitHub discussion. Invite collaborators, post ideas, connect an assistant to that Circle alone and keep a result in Notes ([#148](https://github.com/juw12/cairn/pull/148))
- Focus hides supporting panels and layout controls on this device. Show all restores them without resetting your layout ([#148](https://github.com/juw12/cairn/pull/148))

## Build 138 (2026-12-11): An answer no button says can be typed in the Telegram chat

- Every question from the bot has one more button, Type my answer. Press it, and the next message you send in the chat is the answer, in your own words. The bot says "Got it: ..." and the question shows "You answered:" with your words. Why: when none of the buttons fit, the only ways out were "idk, you decide" or going back to the computer ([#145](https://github.com/juw12/cairn/pull/145))
- A reply to the question's message answers it too, without pressing anything. Before, such a reply went to a computer's AI app as a new question ([#145](https://github.com/juw12/cairn/pull/145))
- The computer reads typed words as it reads a button: cairn telegram answer prints them. It also says that they were typed and are not one of the buttons, and cairn telegram answers marks them "(typed)", so a program does only what the words clearly say ([#145](https://github.com/juw12/cairn/pull/145))
- What it does not do: the buttons stay, and one tap is still enough for every question. After Type my answer the bot waits half an hour for the words; a command such as /status is still a command in that time, and Back to the buttons undoes the press. Typed words have up to 500 characters. A question asked before this build gets the button only when its buttons are shown again ([#145](https://github.com/juw12/cairn/pull/145))

## Build 137 (2026-12-11): Every question from the Telegram bot is one press to answer

- A choice can say what pressing it does: --choice "Send it now | the mail goes out today". The chat shows it under the question as "1 · Send it now: the mail goes out today", and the button reads "1 · Send it now", so the number under the question is the number on the button. Why: a button of 28 characters often could not say what it would start, and the explanation sat somewhere in the paragraph above ([#144](https://github.com/juw12/cairn/pull/144))
- A question that came without choices gets Yes and No (it had only "idk, you decide"). cairn telegram say refuses words that end in a question mark and names cairn telegram ask, so a program cannot put a question in the chat with nothing to press ([#144](https://github.com/juw12/cairn/pull/144))
- A press is confirmed right away with a few words on the screen, "Got it: Send it now". Before, the press showed nothing until the message changed. The message then shows "You answered:" in bold with the choice, and Change my answer brings the buttons and their explanations back ([#144](https://github.com/juw12/cairn/pull/144))
- What it does not do: an answer cannot be typed, it is one of the buttons. A question that was said before this build keeps the look it had. A computer still reads the plain word that was on the button, without its number, so nothing changes for a program that asks. Buttons stay one under the other, and "idk, you decide" stays on every question ([#144](https://github.com/juw12/cairn/pull/144))

## Build 136 (2026-12-11): What the Telegram bot says is laid out, not one block of words

- A long paragraph that a program or an AI app says or asks in the chat (cairn telegram say, cairn telegram ask) is laid out before it is sent: its first sentence alone and in bold, each further sentence a line of its own, and the question it ends on asked by itself. Why: such words came as one block of four or five sentences, and the question was at the end of it. The Worker does it, so it holds for every computer and every program without a change on them ([#143](https://github.com/juw12/cairn/pull/143))
- An answer from a computer's AI app that is written in Markdown is shown as what it meant: a heading in bold, a list as a list, a table as a list under its headings, code as code. Before, every **, # and | was shown as typed. "1) this 2) that 3) the other" written in one line gets a line for each number ([#143](https://github.com/juw12/cairn/pull/143))
- Several things at once are a list, one under the other: what needs a look (in the alert, the overview and a computer's view) and the live sessions under Today were joined with "; " in one line. One thing alone stays a sentence. The overview has an empty line before the computers, before Open and before Waiting for your tap. A waiting question is named there by what it opens with, or cut between two words, not after 60 characters. /help gives each command a line ([#143](https://github.com/juw12/cairn/pull/143))
- What it does not do: short words, and words that already have their lines, go exactly as they came. What a listed command printed (/run) is not touched. Nothing is reworded, shortened or left out, and a computer still reads a question as it was asked. If Telegram cannot read the layout, the same words go as they came, so the layout never costs a message. A paragraph in Chinese is laid out only above 200 characters, as any other ([#143](https://github.com/juw12/cairn/pull/143))

## Build 135 (2026-12-10): Build 134's note corrected: the status is checked every minute, sent at most every 10

- Build 134 said the Telegram status goes every minute. It does not: the watcher checks every minute whether one is due, and a changed status is sent at most every 10 minutes (an unchanged one every 30). Measured on the ASUS with the app closed: sent at 15:22:03 and next at 15:33:01, 10 min 58 s apart. Before build 134 the 10 to 15 minutes of a pass came on top. The note of build 134 and the comments in the code now say this; nothing else changed ([#142](https://github.com/juw12/cairn/pull/142))

## Build 134 (2026-12-10): The Telegram status no longer waits for a pass to finish

- The watcher that starts with the computer now checks once a minute, in a thread of its own, whether the Telegram status is due, as the Cairn app does. A changed status is sent at most every 10 minutes, an unchanged one every 30. Why: it checked only after each pass, and on the ASUS one pass takes 10 to 15 minutes, so with the app closed the bot's figures could be that much older than the 10 minutes ([#141](https://github.com/juw12/cairn/pull/141))
- What lowered the watcher's priority on the ASUS is found: CPU Eco Toggle, a tray tool there that puts hidden Python programs at below normal every 30 s so the apps in use get the processor first. Two test programs started at normal were both lowered 95 s later. The notes in the code that said "some 20 s" now say that. The 5-second check stays: it is what keeps the watcher running where such a tool is ([#141](https://github.com/juw12/cairn/pull/141))
- The tests run once for a change, not three times: a pull request is tested once on Python 3.13 (it ran twice, for the branch and for the pull request, on two Pythons each), and main once on the newest Python. A newer push ends the run it replaces ([#141](https://github.com/juw12/cairn/pull/141))
- What it does not do: one pass from a timer (--once, as the Mac runs it) still hands the status over after that pass. The daily report still goes once a day at the hour you set ([#141](https://github.com/juw12/cairn/pull/141))

## Build 133 (2026-12-10): The watcher starts itself again after every update, not only the first

- A watcher that started itself again after an update now does so after the next update too. Why: started that way, what it says goes to the null device, and on Windows the null device answers "yes, a terminal". So the watcher took itself for one somebody had open, said "stop this watcher and start it again" to nobody, and kept running the old build. On the ASUS it stayed on build 131 after 132 arrived. Now the console itself is asked ([#140](https://github.com/juw12/cairn/pull/140))
- What it does not do: nothing changes on a Mac or on Linux, where the null device was never taken for a terminal. A watcher in a real terminal still leaves the restart to you ([#140](https://github.com/juw12/cairn/pull/140))

## Build 132 (2026-12-10): The watcher stays at normal priority, not only at its start

- The watcher (cairn vibe watch, and one pass with --once) now checks its priority every 5 seconds for as long as it runs and puts itself back to normal. Why: build 131 did it once, at the start. On the ASUS the watcher that started itself after that update was back at below normal within minutes and stopped getting processor time again: a busy computer drops a background process some 20 s after it starts, as the chat's reply runs showed before ([#139](https://github.com/juw12/cairn/pull/139))
- What it does not do: it never goes above normal priority, and off Windows it starts nothing. What drops the priority on that computer is not found; this only undoes it. A pass still takes minutes there, so the status the bot holds can be that old ([#139](https://github.com/juw12/cairn/pull/139))

## Build 131 (2026-12-10): The watcher is not starved on a busy computer

- The watcher (cairn vibe watch, and one pass with --once) puts itself back to normal priority when it starts. Why: Windows hands it a low priority from what started it (sign-in, a scheduled task, a background shell). With the processor at 100% it got 16 seconds of processor time in 13 minutes, one pass never ended, and the Telegram status was not handed over while the app was closed. The desktop app and the chat did this already; the watcher did not ([#138](https://github.com/juw12/cairn/pull/138))
- What it does not do: it never goes above normal priority, and it changes nothing on a Mac. A pass still reads the whole brain several times, so on a busy computer with a large brain it takes minutes, and the status the bot holds can be that old ([#138](https://github.com/juw12/cairn/pull/138))

## Build 130 (2026-12-10): The daily Telegram report is right while the app is closed

- While the desktop app is closed, the watcher that starts with the computer (cairn vibe watch) hands the status to the Telegram bot in its place, and starts on what the chat asked. Why: only the open app did it, so with the app closed the daily report was made of figures from the last time it was open, and a task closed since was still named as open ([#137](https://github.com/juw12/cairn/pull/137))
- That watcher starts itself again when Cairn was updated. Why: it kept running the build it loaded at sign-in until the next sign-in, so after an update it would hand the status over in the old shape. In a terminal it says an update came and leaves the restart to you ([#137](https://github.com/juw12/cairn/pull/137))
- One pass from a timer (cairn vibe watch --once, as the Mac runs it) hands the status over too, unless the app or a watcher that stays is running. Why: on a computer that has no watcher at sign-in, the timer is the only thing that runs while the app is closed ([#137](https://github.com/juw12/cairn/pull/137))
- A task is named without what its title puts in brackets: "Follow up the approval (13B2-66Q0901) with the supplier" is handed over as "Follow up the approval with the supplier". Why: a part number or an order number is detail the reminder does not need, so it stays on the computer; the name is shorter too, and more names fit under the picture ([#137](https://github.com/juw12/cairn/pull/137))
- What it does not do: the watcher does not fetch updates of Cairn itself, the open app does. A computer where neither the app nor the watcher runs still needs a scheduled cairn telegram push. Words outside brackets in a title are handed over as before ([#137](https://github.com/juw12/cairn/pull/137))

## Build 129 (2026-12-10): The one Telegram report a day names what is still open

- Under the overview the daily report (and /status) now names the open tasks, in progress first and then to do, and the questions that still wait for a press on a button. Why: the report said "4 to do" and not which four, and a question nobody pressed was said once and never again, so an open item could sit for days without a word ([#136](https://github.com/juw12/cairn/pull/136))
- It is one message a day, the report that was sent already. An open task or an unanswered question sends nothing by itself, however long it stays open; an hour later and that night nothing more comes. A closed task and an answered question are gone from the next report ([#136](https://github.com/juw12/cairn/pull/136))
- As many names as fit under a picture (Telegram allows 1,024 characters there): eight of 70 characters at most, the rest counted as "+12 more: /tasks". /tasks lists the tasks to do after the ones in progress ([#136](https://github.com/juw12/cairn/pull/136))
- What leaves the computer for it: the titles of tasks to do, eight at most, cut at 70 characters. Before, only the titles of tasks in progress left. The body of a task still never leaves ([#136](https://github.com/juw12/cairn/pull/136))
- What it does not do: it does not ring a second time, sort by due date or say how long something has been open. A computer on an older Cairn names no tasks to do; the names then come from the newest computer that does. The Worker has to be deployed again by whoever holds its Cloudflare account ([#136](https://github.com/juw12/cairn/pull/136))

## Build 128 (2026-12-10): The Telegram bot says what an agent decided, and asks you with a button for each answer

- A program or an agent on a computer can say one thing in the bot's chat: cairn telegram say "Parked 3 tasks. 4 stay open." Why: what an agent decided for you was only written in the chat window of the app it ran in, and you had to open that computer to see it ([#135](https://github.com/juw12/cairn/pull/135))
- It can ask you there too, with a button for each choice, so the answer is one press and nothing is typed: cairn telegram ask "Send the reminder?" --choice "Send it" --choice "Not yet". The press waits on the Worker; cairn telegram answer ID prints it (or ask --wait 600 waits for it), and cairn telegram told ID "..." writes one line under the question saying what came of it and closes it ([#135](https://github.com/juw12/cairn/pull/135))
- Every question gets one more button, "idk, you decide": pressed, the one who asked goes by its own judgement and says what it chose. You can change an answer in the chat until a computer closed the question ([#135](https://github.com/juw12/cairn/pull/135))
- Limits: six buttons of 28 characters, twelve open questions, forty messages a day from all computers together, and a question nobody closed is forgotten after a week. Anything that looks like a key is taken out of the words before they leave the computer ([#135](https://github.com/juw12/cairn/pull/135))
- What it does not do: a press starts nothing by itself. It is read by the program that asked, so a question from a program that has ended is answered to nobody. The Worker has to be deployed again by whoever holds its Cloudflare account; until then say and ask answer that the Worker is from before ([#135](https://github.com/juw12/cairn/pull/135))

## Build 127 (2026-12-08): Cairn Pro can be bought: a sponsorship on GitHub, and your GitHub name is the key

- Cairn Pro is now a sponsorship on GitHub Sponsors: USD 8 a month, or USD 60 once for a year. The Autopilot page has a button for each. After paying, type the GitHub name you paid with in the Cairn Pro box, or run cairn pro activate NAME. Why: the checkout on Polar never opened, so until today nobody could buy it ([#134](https://github.com/juw12/cairn/pull/134))
- It turns on within a day. A name that is not listed yet is kept on this computer and looked up about once an hour, so Cairn Pro turns on by itself; the page and cairn pro status say that it is waiting. A key that works is not replaced by a name that does not ([#134](https://github.com/juw12/cairn/pull/134))
- The name is looked up in a public list, docs/pro-keys.json, which holds a SHA-256 and an end day for each key and no names. The list is downloaded whole, so a GitHub name is never sent anywhere. scripts/pro_sponsors.py writes the list from the sponsorships: a monthly sponsor is listed 40 days ahead and topped up while the sponsorship runs, a one-time payment is listed for a year, and an ended entry is taken off ([#134](https://github.com/juw12/cairn/pull/134))
- What it does not do: the list is written from the maker's computer about once an hour while it is on, not the moment you pay. Someone who guesses a sponsor's GitHub name can use it as a key; as before this is a fair-play check, not copy protection. A key that is not on the list and is too long to be a GitHub name is still asked about on Polar ([#134](https://github.com/juw12/cairn/pull/134))

## Build 126 (2026-12-07): cairn doctor: is the brain in order for an assistant that starts with no memory

- cairn doctor walks the brain the way a new AI assistant would and names what is in its way: no entry file, a brief too big to load, a number that names two decisions, links that lead nowhere, decisions and tasks left open for long, notes without a header, empty notes, two notes with one title, sessions shipped with no check. Each finding says how to fix it and names the first five places it was found (--all names every one), and the command exits 1 when something is in the way (--strict for anything to tidy, --json for the report). For a number used twice it says which file keeps the number, the free number for the other and how many links lead to it. Why: measured on a brain of 8,793 notes on 7 Dec 2026, nothing in Cairn said that two decisions shared the number mac-0004 or that 27 links led to no note ([#130](https://github.com/juw12/cairn/pull/130))
- The brief (CONTEXT.md, cairn context, the MCP tool and the memory skill's recall.py brief) is never over 8,000 tokens. A list that fits is printed in full as before; a longer one shows its newest notes by title and says how many more there are and how to list them. Why: on the same brain the brief was 151,581 characters, about 37,900 tokens, because 151 open decisions and 204 tasks were printed in full; it is now about 5,800 ([#130](https://github.com/juw12/cairn/pull/130))
- cairn doctor --fix writes what Cairn can write: AGENTS.md at the top of the brain, which says where things are and is the file most AI apps read first, and a CONTEXT.md in each folder of notes with what goes in it, how a note there is made and how it is checked. --pointers adds a one-line CLAUDE.md and GEMINI.md. cairn init does the same for a new brain. A file a person wrote is never changed. AGENTS.md, CLAUDE.md and GEMINI.md at the top of the brain, and files whose header says type: contract or type: index, are read by assistants and no longer listed as notes. What Cairn writes holds no counts and no dates, so two computers that share a brain write the same text ([#130](https://github.com/juw12/cairn/pull/130))
- A session names its check as it ends: cairn vibe end --result shipped --check "pass: 71 tests", and remember.py finish shipped "..." --check "..." in the memory skill. The check is logged as a pass or a fail before the end, and shipped work without one is told so and counted by doctor ([#130](https://github.com/juw12/cairn/pull/130))
- cairn scaffold makes a workspace an assistant can walk without being told: pipeline (numbered steps, each with a contract and an output folder), library (records copied from one template) and map (what a repo or vault holds and what a change moves). cairn doctor checks that every contract names its inputs, process, outputs and one check and that its inputs are there, and says where each pipeline stands from its files: empty, made, passed, or stopped at a failed check.md ([#130](https://github.com/juw12/cairn/pull/130))
- The Today page has a Brain health block with the same check. It runs when you ask, because reading every link of a big brain takes a moment, and can be folded, moved and hidden like the others. Assistants can ask too: the MCP tool doctor and recall.py doctor. cairn index FOLDER writes that folder's _index.md: how many notes, by status and month, and the newest by name ([#130](https://github.com/juw12/cairn/pull/130))
- In the brief, a title longer than 160 characters is cut at the end of a word. What it does not do: doctor does not move, rename or delete a note, and --fix does not fill in a scaffolded contract. A note nothing links to is not counted as a fault, because tasks and decisions are found by search. An _index.md is written only when asked for, since it changes with every note and two computers would write two versions. The method is ICM (Van Clief and McDermott, arXiv:2603.16021) ([#130](https://github.com/juw12/cairn/pull/130))

## Build 125 (2026-12-04): The Market block says when the stall counts more projects than the ranking

- When the maker's price file has prices or listings for repos that are not on the Projects page, the Market block says how many, and that the ranking leaves out archived repos, forks and repos it cannot see. Why: Makerstall counted 39 projects with a price for one maker and Cairn 30, and nothing on either page explained the nine ([#128](https://github.com/juw12/cairn/pull/128))

## Build 124 (2026-12-04): The Projects page shows the market: prices and listings from Makerstall

- A project the maker put a price on shows that price on its card, in the maker's own words ($5 or free, Free), with the launch sites it is listed on and the link to pay. Why: the ranking said how good each project is, and what it costs and where it is on sale was only on Makerstall, a second app to open for the same list of repos ([#126](https://github.com/juw12/cairn/pull/126))
- A Market block on the page counts the projects with a price, free to use and listed, shows the next five launch dates and opens the maker's stall on Makerstall. A Market row in the filter narrows the list to those with a price, free to use or listed on a launch site. The block can be folded, moved and hidden like the others ([#126](https://github.com/juw12/cairn/pull/126))
- Cairn keeps no price list of its own. It reads the file Makerstall reads: makerstall.json in the maker's profile repo, or the copy Makerstall hosts for that maker. A price changed there shows in both apps. The answer is kept for an hour and when Makerstall cannot be reached; Re-rank reads it again at once. A price never changes a score ([#126](https://github.com/juw12/cairn/pull/126))
- A repo's page shows its price and a link to the stall. With Keep a ranking note in the brain on, the note gets a Price column when any project has a price, so the assistants that read the brain know the prices too ([#126](https://github.com/juw12/cairn/pull/126))
- An address can name whose projects to rank: #/projects/juw12 opens that ranking and #/projects/juw12/cairn that repo's page, for anyone, without a brain or a sign-in and without changing the owner this device remembers. Makerstall links here from a stall ([#126](https://github.com/juw12/cairn/pull/126))
- What it does not do: Cairn does not set or change a price (that is done in the maker's file, with Makerstall), takes no payment and counts no sales. Text in a maker's file is cut to length and shown as plain text, and only https links are kept ([#126](https://github.com/juw12/cairn/pull/126))

## Build 123 (2026-12-02): Dashboards on the phone from more than one computer

- Two computers can show their dashboards on the same phone page. Each computer replaces only its own pages when it publishes and keeps the pages of the others as they are. Why: Pocket Meter moved to the Mac and Millennium stayed on the ASUS, and a publish used to replace the whole list, so the last computer to publish would have taken the other's tab off the phone. A page keeps its place in the row of tabs ([#125](https://github.com/juw12/cairn/pull/125))
- The phone names the computer a page waits for. Under a tab whose computer went quiet it now reads, for example, 'ASUS last sent its pages 5 d ago; this page waits for that computer', and a tab whose computer is on stays without the warning. Before, one line 'PC last checked in 5 d ago' stood under every tab and did not say that only that computer can refresh the page ([#125](https://github.com/juw12/cairn/pull/125))
- A page id belongs to one computer. The computer that publishes an id takes that page over, which is how a page moves from one computer to another; a page a computer took off its own list goes with its next publish. Two computers that publish in the same moment do not lose each other's page: the publish looks at the branch again before it moves it ([#125](https://github.com/juw12/cairn/pull/125))
- What it does not do: a computer that no longer publishes anything leaves its last pages on the phone, marked with how long ago it sent them, until a computer publishes the same id. Every computer needs this build before two of them publish: an older build still replaces the whole list. Scheduling is still Windows only (cairn dashboards schedule); on a Mac a launch agent runs cairn dashboards publish ([#125](https://github.com/juw12/cairn/pull/125))

## Build 122 (2026-11-30): The Telegram bot: orders in plain words, the load limit, and buttons instead of commands

- An order no longer needs /do. Plain words that begin like one (pull the repos, restart the tunnel, please update the app; not when they end in a question mark) are offered with the Run on ... button, and with Only answer beside it for when it was a question after all. Nothing starts without the press. Where no computer takes orders the words stay a question ([#123](https://github.com/juw12/cairn/pull/123))
- A computer that is over the brain's load limit is given no question and no order from the chat, as it starts no work another computer left for it. Why: on 30 Nov the ASUS was over its limit for hours (a local model at 99% of the processor) and held back the work handed to it, as it should; the bot would have started its AI app all the same. The chat is told why ('ASUS is over its load limit (processor 99% busy ...)') and which computer can take it instead; the computer's page and the report say it too. A listed command still runs ([#123](https://github.com/juw12/cairn/pull/123))
- Buttons instead of commands to remember: Run a command under a report where a computer lists one, Turn alerts off under an alert, the views, Run a command and the alerts switch under /help, and Status under a refusal ([#123](https://github.com/juw12/cairn/pull/123))
- What it does not do: the bot does not understand the words. An order that begins with another word ('the tunnel needs a restart') is taken as a question; say /do for it ([#123](https://github.com/juw12/cairn/pull/123))

## Build 121 (2026-11-30): Ask the Telegram bot, and tell a computer what to do

- A question in the bot's chat, in plain words or after /ask, is answered by a computer that is on: its own AI app (OpenCode) looks in the brain and is told to change nothing. Why: the bot could only report, and 'what did I ship today' or 'what is still open' needed a computer in front of you. A real question on the Mac came back in 137 seconds ([#122](https://github.com/juw12/cairn/pull/122))
- /do has a computer carry something out. The bot asks back with a Run on ... button, so a slip of the thumb starts nothing; after the press that computer's AI app does it, with the rules of work one computer leaves for another, and says what it did. /run starts a command you listed on a computer (cairn telegram action add NAME -- COMMAND); the chat sees the command's name only ([#122](https://github.com/juw12/cairn/pull/122))
- A computer takes nothing until its owner says so on that computer: cairn telegram allow ask, cairn telegram allow ask do, cairn telegram allow none. The Worker only keeps a request until the computer fetches it, once a minute, and a computer with a key of its own fetches only its own. What nobody fetched in 30 minutes is dropped and the chat is told; each request starts once and its answer is handed in once ([#122](https://github.com/juw12/cairn/pull/122))
- The bot says what happens: 'Asked Mac. Its answer comes here', then 'Mac is on it since 21:12' on the same line, then the answer as a reply to your message. A computer's short name first picks it (mac what is open). A refusal says why and what to type: the computer is quiet, or it does not take orders and which command switches that on ([#122](https://github.com/juw12/cairn/pull/122))
- Three lists under the report and as commands: Live (/live: each running session, its computer, since when, how far), Tasks (/tasks: the ones in progress) and Handoffs (/handoffs: what waits between the computers and whether it was picked up). Each is a picture that takes the place of the one shown ([#122](https://github.com/juw12/cairn/pull/122))
- Something new that needs a look is said by itself, once: the watcher stopped, the brain is not on GitHub, a check failed. Not again for 12 hours, six messages a day at most, and /alerts off stops it. The daily report says it as before ([#122](https://github.com/juw12/cairn/pull/122))
- What it does not do: an answer takes minutes, not seconds, because a computer looks once a minute and an AI app then reads the brain. A request cannot be stopped once the computer has started on it. The titles of tasks in progress and of open handoffs now leave the computer with its status, beside the session titles ([#122](https://github.com/juw12/cairn/pull/122))

## Build 120 (2026-11-29): The Telegram bot reports every computer, with a picture and buttons

- The Telegram bot reports every computer that shares the brain, not only the one that set it up. Why: the report said how the ASUS was doing and nothing about the Mac, and when the ASUS was off there was no telling whether the Mac was on. The Worker now keeps the latest figures of each computer and shows one that stopped reporting as quiet, with since when ([#121](https://github.com/juw12/cairn/pull/121))
- A second computer joins with cairn telegram join --worker <address>. It makes a key of its own and gives the Worker only that key's SHA-256, so the first computer's key never has to travel. The bot asks in the chat, '"MacBook Pro 15,4" asks to report here too (code 4F2A). Add it?', with an Add it button; cairn telegram add NAME on the first computer does the same. A computer that was let in can hand over its own status and nothing else ([#121](https://github.com/juw12/cairn/pull/121))
- The report is shorter: one picture and five lines instead of some twelve lines of text. The picture shows each computer (on or quiet, processor, memory, its sessions today), the day in four figures and the session time of the last seven days. The Worker draws it itself from letters drawn beforehand (the app's own font), about 12 to 20 ms of processor time on Cloudflare ([#121](https://github.com/juw12/cairn/pull/121))
- Buttons under the report: one for each computer (load, power, network, the app, the brain's sync, the watcher, time at the keyboard by hour), Today (how the sessions stand, checks, tasks, GitHub Actions minutes, what is live) and Refresh. The pressed view takes the place of the one shown, so the chat does not fill up. /today and /help are new commands ([#121](https://github.com/juw12/cairn/pull/121))
- The bot has a profile: what it does (about and description), a menu of its commands, and the app's icon as its photo. The Worker writes it itself, once, also when it is put over an older Worker; cairn telegram profile writes it again. The bot's name is left as you chose it, and a photo you gave it is kept ([#121](https://github.com/juw12/cairn/pull/121))
- cairn telegram push hands the status over when it is due and is quiet otherwise, for a computer whose desktop app is not open: a scheduled task runs it. A closed app is then said as closed and is not a problem, and its watcher is not counted as stopped ([#121](https://github.com/juw12/cairn/pull/121))
- A commit that waits for its push is a problem only after half an hour, not at the moment between a commit and the next sync. The load is read from the computer itself when the watcher's note of it is older than 20 minutes. On a Mac with the Python from python.org the Worker is reached with macOS's own certificates ([#121](https://github.com/juw12/cairn/pull/121))
- What it does not do: the Worker has to be deployed again by whoever holds its Cloudflare account, and until then it goes on sending the old text. A request that Cloudflare cuts off for processor time sends nothing, so the second try (Telegram's, or the next hour's) answers in words with the same buttons instead of a picture ([#121](https://github.com/juw12/cairn/pull/121))

## Build 119 (2026-11-27): Every chat is on the Vibe page from its first command

- A chat of an AI app that has the brain as its memory (Vector, and Claude Code or Codex when connected) is now on the Vibe page from the first command it runs, without the assistant having to start a session. Why: Cairn does not read an app's chats, so a chat was only there when the assistant remembered cairn vibe start. On 27 Nov a chat on the ASUS had drafted mail since the morning and written each turn in the journal, and from the Mac nobody could tell whether it was still running: it had no session ([#120](https://github.com/juw12/cairn/pull/120))
- How: the memory skill checks the chat in each time recall.py or remember.py runs. The first command opens a live session note, every later one is a sign of life (turn_at, written at most once in 5 minutes), and what the chat saves is logged as a step by itself: a note, a decision, a message for another computer, and a journal line written with cairn log in the chat's folder ([#120](https://github.com/juw12/cairn/pull/120))
- Three commands for the chat: recall.py rules --task "the request" names the session, remember.py step "what was just done" --progress 40 logs a step, remember.py finish shipped|partial|dropped|done "what came out" ends it. recall.py rules tells the chat where its session is and what to run ([#120](https://github.com/juw12/cairn/pull/120))
- Which chat is calling is told by the folder the command runs in, the chat's own working folder. No file of the AI app is read. Two chats that share one project folder share one session. The folder is written as ~/... so no user name is in the note ([#120](https://github.com/juw12/cairn/pull/120))
- cairn vibe start in a chat's folder names the chat's session instead of opening a second one (run from another folder with --agent, it names the one nameless chat of that app that checked in within the last 15 minutes), and cairn vibe log, check and end there mean the chat's session when none is named. Before, a step with several sessions live on the computer was refused until one was named ([#120](https://github.com/juw12/cairn/pull/120))
- A chat that never said what it was doing is taken off the page after 1 hour without a sign of life, a named one after 4 hours as before; the chat's next command puts it back. After remember.py finish, the chat's closing commands (a record, a handoff) open nothing new for 10 minutes; a new request is a new session. A session that ended for silence more than 12 hours ago is not gone on with, so the next chat in a shared project folder gets a note of its own ([#120](https://github.com/juw12/cairn/pull/120))
- After remember.py begin and step the chat is told what cairn vibe log tells it: that its work was handed to another computer, its place among the running sessions, and that the computer is over its load limit. recall.py rules still begins with HAND-OVER IS ON while that is on ([#120](https://github.com/juw12/cairn/pull/120))
- What it does not do: it does not see a chat that never runs the skill or the cairn command, and it cannot tell that a chat's window was closed. OpenCode's chats are left to the watcher, which reads them from OpenCode's own database. CAIRN_NO_CHECKIN=1 switches the check-in off ([#120](https://github.com/juw12/cairn/pull/120))

## Build 118 (2026-11-23): On Windows a running session is seen as running again

- A session note whose lines end in \r\n (written on Windows, or brought by git where core.autocrlf is on, as on the ASUS) was never seen as running: Priority on Vibe and the MCP tool priority left it out and said 'No session is running'. The four line rules that read a note's top (status: live, the numbered priority lines, Agent: and machine:) now allow the \r at a line's end ([#115](https://github.com/juw12/cairn/pull/115))

## Build 117 (2026-11-23): Cloud backup on Windows deletes a repo's mirror before it packs the archive

- On Windows the mirror of a repo stayed on the disk next to its bundle and archive: git writes its objects read-only there, and the folder was deleted with errors ignored, so nothing was deleted. Every folder the cloud backup deletes now goes through remove_tree, which clears the read-only mark and tries again, and still never stops a run. Found on the ASUS: test_the_mirror_is_gone_before_the_archive_is_made failed there (a mirror beside 2 of 3 archives) and passes now ([#114](https://github.com/juw12/cairn/pull/114))
- A test of cairn connect compared a Windows path with the JSON text it is written in, where every backslash is doubled; it reads the JSON now ([#114](https://github.com/juw12/cairn/pull/114))

## Build 116 (2026-11-23): A brain that keeps failing to sync is shown, not only logged

- The desktop app counts background syncs that fail one after another. From the third in a row it shows a notification, 'Cairn has not synced for N passes in a row', with git's last sentence; one good pass starts the count again and is written to the log. Why: on the ASUS the brain went six hours without a live sync on 21 Nov and fifteen on 22 Nov (a crash, a corrupt git index, and Cairn not started again), and each time the only trace was a line in cairn.log. A sync you start yourself is still shown at once when it fails ([#113](https://github.com/juw12/cairn/pull/113))

## Build 115 (2026-11-22): A load limit every computer of the brain follows

- Every computer of the brain follows one load limit: the processor's average use over an hour (75% unless changed), or memory that stays 90% full for 15 minutes. Why: a laptop that ran several assistants for 100 hours at about 80% of its processor lost its drive in the middle of the work, and its load note had called every one of those hours medium. A level describes a moment; the limit describes the stretch ([#112](https://github.com/juw12/cairn/pull/112))
- Over its limit, a computer's assistants are told at their next step to start nothing heavy until it has rested: cairn vibe start, log and check print a block that begins with LOAD LIMIT, with the figures, and the MCP tool priority says the same to an assistant that never logs. A second block, RESTART DUE, is added when the computer is over its limit and has also been up 72 hours; one that idles for two weeks is not nagged about it ([#112](https://github.com/juw12/cairn/pull/112))
- Cairn starts no work another computer left for an app of a computer that is over its limit. The handoff waits and is started by the watcher's first pass after the computer has rested, which is once the average is 5 points under the limit ([#112](https://github.com/juw12/cairn/pull/112))
- The computer's card on Vibe says Over its load limit, with the figures and since when, on every device: it travels in the computer's note in machines/. Under its limit the card is as it was ([#112](https://github.com/juw12/cairn/pull/112))
- cairn vibe limit shows the limit and every computer of the brain against it. cairn vibe limit --processor 70 --minutes 45 --memory 90 --restart-hours 72 changes it, cairn vibe limit off switches it off. The numbers are one small file, CAIRN-LIMIT.md, so every computer follows the same ones; without the file the defaults hold ([#112](https://github.com/juw12/cairn/pull/112))
- Each computer measures itself with the watcher's look once a minute, kept for four hours in a file next to the watcher's state and never synced. Nothing is claimed while nobody has looked for 5 minutes: a closed Cairn or a sleeping computer is not judged from an old average ([#112](https://github.com/juw12/cairn/pull/112))
- What it does not do: Cairn stops and slows no program, and reads no temperature. It limits the work that makes the heat. Holding busy programs back is Spry's work, which follows a limit of the same shape from version 0.7.0 ([#112](https://github.com/juw12/cairn/pull/112))
- Fixed on the way: on an iPhone, Safari zoomed the whole Vibe page in when the field that logs a step (or its kind) was tapped, because their text was 14 px. On a touch screen it is 16 px now ([#112](https://github.com/juw12/cairn/pull/112))

## Build 114 (2026-11-22): Home on a phone: one day's bar is wide enough to tap

- On a touch screen each bar of Home's chart is 24 px wide, where 30 days gave 12 px and 90 days 4 px. A chart of more than 14 days is slid sideways and opens at today ([#111](https://github.com/juw12/cairn/pull/111))
- A link written as a button inside a line of text is 30 px high on a touch screen, where it was 20 ([#111](https://github.com/juw12/cairn/pull/111))

## Build 113 (2026-11-22): Projects no longer stop at Couldn't load the repos on the computer itself

- Fixed: Projects showed Couldn't load the repos. Without a sign-in in the page, Cairn asked GitHub anonymously, and GitHub gives 60 such answers an hour to everyone behind the same internet address. On the computer Cairn runs on, the page now reads GitHub through the GitHub CLI's sign-in of that computer (the account picked under Pushes from this computer on Vibe), which gets 5,000 an hour. The same goes for a repo's own page and for People ([#110](https://github.com/juw12/cairn/pull/110))
- The status line of the ranking says whose sign-in was used: asked GitHub as NAME (this computer's sign-in). With it the owner's private repos that account was let into are ranked too, and tests and CI are looked up for 60 repos per refresh instead of 12 ([#110](https://github.com/juw12/cairn/pull/110))
- Reads only: the local server passes on a short list of GitHub reads (users, orgs, repos, repository search), nothing that changes anything. The page never holds the token, and a paired phone does not get this: it asks GitHub itself, as before. A sign-in in the page still comes first, and without a GitHub CLI sign-in everything works as it did ([#110](https://github.com/juw12/cairn/pull/110))
- When GitHub cannot be asked at all (its hourly limit, no network), Projects shows the list of your last visit and says how old it is, instead of an empty page ([#110](https://github.com/juw12/cairn/pull/110))
- CAIRN_NO_GITHUB_READ=1 switches the reading through the computer's sign-in off ([#110](https://github.com/juw12/cairn/pull/110))

## Build 112 (2026-11-22): A session that never runs cairn vibe can ask for its place in your order

- The Cairn MCP server has a tool, priority: an assistant names the folder it works in (or its session) and is told its place among the running sessions, the same words cairn vibe log prints. A session the watcher found by itself, such as an OpenCode run, was ordered on the page and never told its place ([#109](https://github.com/juw12/cairn/pull/109))
- The tool only reads: it does not change the order, and it says so when no order is set ([#109](https://github.com/juw12/cairn/pull/109))

## Build 111 (2026-11-22): The Vibe page on a phone: everything pressed is big enough to hit, and Safari no longer zooms on Capture

- On a touch screen the things to press on Vibe that were 10 to 22 px high are at least 32 px to the finger: a session's title and its fold arrow in Live recap, a lane's title and the agent groups in Overview, a piece of the overview bar, the folds in Chats' work, effort and usage. What is drawn keeps its size ([#108](https://github.com/juw12/cairn/pull/108))
- The Capture field has 16 px text on a touch screen, on every page: Safari on an iPhone zoomed the whole page when it was tapped ([#108](https://github.com/juw12/cairn/pull/108))
- Last 14 days: a day's column takes a press a little into the gaps beside it, so it is wide enough on a 360 px phone ([#108](https://github.com/juw12/cairn/pull/108))

## Build 110 (2026-11-22): Projects sort themselves into categories, read A to Z, and can be filtered; any block can be hidden

- Projects: Cairn sorts every repo into a category by itself (AI and agents, Games, Engineering and science, Money and work, and nine more), from the repo's topics on GitHub, its name and its description. Each project shows its category; point at it to see which words decided it. To move a project, change its topics on GitHub ([#107](https://github.com/juw12/cairn/pull/107))
- Projects: next to Overall, Most solid and Most potential there is A to Z. It orders by name and keeps each project's place in the overall ranking as its number ([#107](https://github.com/juw12/cairn/pull/107))
- Projects: One list or By category. By category gives one group per category with its count; a group folds with its arrow and stays the way you leave it ([#107](https://github.com/juw12/cairn/pull/107))
- Projects: a filter. Type a name, a word or a language, and press chips for Category, Tier and Public or Private. Chips of one row add up, rows narrow each other, Show all clears it. The choice is kept on the device; the numbers and the recap above still count every project ([#107](https://github.com/juw12/cairn/pull/107))
- Every block of every page (Today, Vibe, Projects, People, Proof, Journal and the others) has a cross next to its arrows that hides it. Hidden blocks are named in a line under the blocks: press one to show it again, or Show all. Reset layout brings everything back. Nothing in the brain is deleted by it, and the choice is kept in CAIRN-LAYOUT.md, so every device shows the same ([#107](https://github.com/juw12/cairn/pull/107))
- On a phone: the arrows and the cross on a block are 40 px instead of 26, links on a project are tall enough for a finger, and the capture bar and the fields on Projects and the welcome page no longer make Safari zoom in ([#107](https://github.com/juw12/cairn/pull/107))

## Build 109 (2026-11-22): A Mac copy installed without Git says that it does not update itself

- On a Mac without Git the installer unpacks an archive, and that copy never takes a new build. Settings and Version history now say so, with the install line and a button that copies it, where Settings said updates come with your package manager ([#106](https://github.com/juw12/cairn/pull/106))

## Build 108 (2026-11-22): A step names its session when several are live, and a message is never called sent on a guess

- cairn vibe log, skill, check and end without --session: with several sessions live on this computer the step is refused and the sentence names them, where it went into the newest one, which was another chat's as often as not ([#105](https://github.com/juw12/cairn/pull/105))
- A session the watcher keeps for another app's runs is never picked for a step that names no session ([#105](https://github.com/juw12/cairn/pull/105))
- Fixed: when git did not answer in time, a message for another computer counted as sent. It now counts as unsent, is asked about once more with a longer limit, and goes with the next sync; the writer is told Not sent yet, also when a sync command ended well and sent nothing ([#105](https://github.com/juw12/cairn/pull/105))

## Build 107 (2026-11-22): Claude Code is no longer one of the apps to choose

- Chats' work on Vibe offers Vector and OpenCode for a handed chat, and OpenCode for prompts from the phone. Claude Code is taken out: it is not used here. A choice of Claude Code made before falls back to OpenCode ([#104](https://github.com/juw12/cairn/pull/104))

## Build 106 (2026-11-22): An app started for a handoff keeps running when the watcher's pass ends

- Fixed: on a computer whose watcher makes one pass and ends (cairn vibe watch --once from a timer, as on the Mac), an app started for a handoff was ended with it, after picked-up had been said. The app now runs in a process of its own (cairn handoff run), on every computer ([#103](https://github.com/juw12/cairn/pull/103))
- One run at a time across processes: a second pass does not start another while one is at work ([#103](https://github.com/juw12/cairn/pull/103))

## Build 105 (2026-11-22): Choose the computer and the AI app for one chat, and for prompts from the phone

- A chat's work is done on the computer the chat was started on. Chats' work on Vibe no longer has a switch that hands every chat over: nothing is handed by itself, one chat is handed with Hand to on its row ([#102](https://github.com/juw12/cairn/pull/102))
- Choose the AI app that does a handed chat on the other computer: Vector, OpenCode or Claude Code. OpenCode and Claude Code run with nobody at the computer, so Cairn there starts them by itself within a minute, says picked-up and answers done with what the app said. Vector cannot be started from outside: the work waits until a Vector chat there picks it up, as before ([#102](https://github.com/juw12/cairn/pull/102))
- New on Chats' work, Prompts from the phone: the computer that carries out a prompt you send from the phone to a finished chat of this computer, and the app that does it (OpenCode or Claude Code). The phone desk of Vector Relay follows it ([#102](https://github.com/juw12/cairn/pull/102))
- From a terminal: cairn vibe hand COMPUTER --session NAME --agent NAME, cairn vibe hand phone COMPUTER --agent NAME (here: this computer), cairn handoff ask TITLE --to COMPUTER --agent NAME (leaves work for an app there and waits for its answer) and cairn handoff run (starts what was left here that way). CAIRN_NO_RUNNER=1 stops a computer from starting apps by itself ([#102](https://github.com/juw12/cairn/pull/102))
- The old switch for all chats is still in cairn vibe hand COMPUTER. While it is on, Chats' work says so and has one button that turns it off ([#102](https://github.com/juw12/cairn/pull/102))

## Build 104 (2026-11-22): Put the running sessions in your order of importance

- Vibe has a new block, Priority: the running sessions of every computer in one list. Put the most important one at the top and the others under it in order, with Top, up and down on each row, or by dragging its handle ([#101](https://github.com/juw12/cairn/pull/101))
- The order is kept in the brain (CAIRN-PRIORITY.md), so the desktop app, the web app and the phone show the same list and any of them can change it. A change made elsewhere shows within seconds ([#101](https://github.com/juw12/cairn/pull/101))
- An assistant that logs its steps is told its place at its next one: cairn vibe start, log and check print which number its session is, which ones come before it, and that the lower number goes first where chats need the same thing (your answer, a repo, the computer's processor, memory or disk, build minutes). Nothing is stopped or slowed by Cairn, and a session a watcher found by itself (an OpenCode chat) is ordered on the page and is not told ([#101](https://github.com/juw12/cairn/pull/101))
- The live recap follows your order once there is one, and each running row carries its number. A new session joins at the bottom until you move it; a session that ended leaves the list by itself. Forget the order puts the list back to the order the sessions started in ([#101](https://github.com/juw12/cairn/pull/101))
- From a terminal: cairn vibe rank (the list), cairn vibe rank SESSION --to top, up, down, bottom or a number, and cairn vibe rank --reset ([#101](https://github.com/juw12/cairn/pull/101))

## Build 103 (2026-11-22): Pick the chat to hand over in the Chats' work block itself

- Chats' work on Vibe now lists the live chats of this computer under the switch, newest first, each with Hand to. Before, that button was only on the chat's row in the live recap, which is out of sight when that block is folded or far down the page ([#100](https://github.com/juw12/cairn/pull/100))
- With more than six live chats the list starts folded to one line, Or one chat alone, and stays the way you leave it ([#100](https://github.com/juw12/cairn/pull/100))

## Build 102 (2026-11-22): Let another computer do the work of this one's chats, and take it back

- Vibe has a new block, Chats' work, with one chip per computer of your brain. Press another computer and the assistants on this one stop doing the work themselves: each chat leaves its work for that computer as a handoff, follows the answers and checks the result. Press This computer and they do it themselves again ([#98](https://github.com/juw12/cairn/pull/98))
- Nothing is interrupted and nothing is sent by the switch itself. A running chat is told at its next step (cairn vibe log says so), a new chat when it starts (the memory skill's rules begin with it). What only this computer can do is still done here ([#98](https://github.com/juw12/cairn/pull/98))
- One chat alone: a live session of this computer has Hand to on its row in the live recap. Cairn writes the handoff itself, from the session's goal and its log so far, and marks the session, which every device then shows as handed. Take back on the same row closes that conversation so the other computer stops ([#98](https://github.com/juw12/cairn/pull/98))
- What moves is the work, not the conversation: an AI app keeps its chats to itself. The other computer does the work when a chat there picks the handoff up ([#98](https://github.com/juw12/cairn/pull/98))
- From a terminal: cairn vibe hand (where the work goes), cairn vibe hand NAME, cairn vibe hand here, and --session NAME for one session ([#98](https://github.com/juw12/cairn/pull/98))

## Build 101 (2026-11-22): The network under the computer: which Wi-Fi, how the internet answers, how fast

- The computer on the Vibe page now shows its network: the Wi-Fi's name, whether it is a phone's hotspot, the kind of Wi-Fi and its band, how strong the signal is and the link rate to the router. On a cable it says so ([#99](https://github.com/juw12/cairn/pull/99))
- Next to it: whether the internet answers and how long a small request takes, checked every half minute with a request of under 1 kB, and how much is going down and up right now. A badge says Internet good, Internet slow (half a second or more) or No internet
- When the internet is slow or gone the block says what that means for the work: an assistant that runs online answers late or not at all, while a model that runs on the computer itself is not held up
- Measure speed downloads for up to 4 seconds (8 MB at most) and says how fast the internet really comes down. It runs only when pressed, because on a phone's hotspot those megabytes are counted. The link rate is only the stretch to the router: a strong 192 Mbit/s Wi-Fi can sit on a slow hotspot
- The other computer's network shows too, from the note its watcher writes, and a change (the internet gone, back, or slow) is written at once
- macOS 14.4 and later, and Windows 11 24H2 without location permission, keep the Wi-Fi's name from apps. The block says so and shows everything else
- Version history no longer turns every apostrophe into a link to pull request 39 ([#99](https://github.com/juw12/cairn/pull/99))

## Build 100 (2026-11-22): Cairn for Mac

- The desktop app can now be had on a Mac: one line pasted in Terminal installs it, with no admin rights and no password, and puts Cairn.app in your Applications folder. It is the same app as on Windows: your notes open by themselves, one Sync button, and it updates itself ([#90](https://github.com/juw12/cairn/pull/90))
- On a Mac, closing the window keeps Cairn in the menu bar, and a click on its Dock icon brings the window back
- The welcome page offers the Mac line first when it is opened on a Mac, and the Windows download first everywhere else
- On a Mac the desktop app now finds the Obsidian vault you used last. It looked in the place Linux keeps that list, so a Mac always started with an empty brain

## Build 99 (2026-11-22): A second copy of your brain in a cloud drive, locked first

- Vibe has a new block, Cloud backup, with one button: it locks the brain's whole history in an archive on this computer and sends it to a cloud drive (TeraBox), for the day GitHub is the thing that fails. While Cairn is open it also does this once a day by itself
- It is off until you set it up on a computer: cairn cloud setup checks what it needs (git, 7-Zip, Chrome), makes the key and opens the drive's sign-in window for you. Until then the block shows that one command and nothing else, and on a phone it is not there
- Every archive is 7-Zip with AES-256 and hidden file names, holding one git bundle: a complete repository in one file. The key is made on your computer and never leaves it. Each folder on the drive says how to get its contents back
- With cairn cloud setup --repos it keeps every GitHub repo of yours too (forks left out): all of them the first time, then once a week only those that were pushed since
- Nothing on the drive is replaced under its own name. Each run makes a new dated folder; the two newest copies of the brain are kept and older ones go to the drive's recycle bin only after the new one has been checked
- Archives are made and sent a few at a time and deleted from this computer once they are up, and a repo that would leave less than 2 GB free waits
- TeraBox has no upload tool for a personal account, so Cairn steers its own web page in a Chrome profile you sign in to once. When TeraBox changes its page or signs you out, a run stops, says so on the block, and changes nothing
- From a terminal: cairn cloud (what the drive holds), sync, auto on|off, repos on|off, key --show, window, off

## Build 97 (2026-11-21): A phone takes a new build at once, and says which build it runs

- Cairn now looks for a newer build by itself, each time it comes back to the front and every ten minutes while it stays open. Before, only the browser’s background worker looked, which on a phone’s home-screen app can be slow and never says anything ([#86](https://github.com/juw12/cairn/pull/86))
- A newer build is said out loud (“Cairn build 97 is ready”) with an Update now button, and the menu shows “Update to build 97” until it is taken. Coming back to Cairn after a while takes it at once; while you are busy it waits for a pause, as before ([#86](https://github.com/juw12/cairn/pull/86))
- Version history names the build this page really runs. A page left open since yesterday used to say it was on the newest build while still running the old one. It now says which build it is on and offers the newer one with Update now ([#86](https://github.com/juw12/cairn/pull/86))
- A page that was open during the very first install used to ignore every later update for as long as it stayed open. It no longer does ([#86](https://github.com/juw12/cairn/pull/86))

## Build 96 (2026-11-21): Cairn Pro: the Autopilot takes more than one goal with a licence key

- The Autopilot is now the paid part of Cairn; everything else stays free. The first goal on a computer is free. After that a new goal needs a Cairn Pro licence key. Goals already handed over keep running ([#85](https://github.com/juw12/cairn/pull/85))
- Cairn Pro is a subscription on Polar, USD 8 a month or USD 60 a year. The key comes by email after the purchase and goes in the box under the goal form on the Autopilot page, or in cairn pro activate KEY. cairn pro status shows where it stands and cairn pro remove takes the key off this computer ([#85](https://github.com/juw12/cairn/pull/85))
- The key is checked with Polar once a day. When Polar cannot be reached, a key that was good stays good for 14 days, and a proxy error page or a timeout is not read as a bad key ([#85](https://github.com/juw12/cairn/pull/85))
- Only the key and whether it is good are kept, in ~/.cairn/pro.json on this computer. Nothing about the buyer is stored, and the page sees only the last four characters of the key ([#85](https://github.com/juw12/cairn/pull/85))
- Not in this build: the source is open, so the check asks for fair play and is not a lock. A comment on a finished goal can still start it again without a key

## Build 95 (2026-11-21): A diary of each day, for every computer

- Journal has a second tab, Diary: one row per day for the last 30 days with a score out of 100 and its stars, the time at the screen, the tasks asked of the assistants and how many finished, the assistants' working time, the processor and memory in use and the tokens
- The score is worked out in the page from three parts: 35 for the screen time against 8 hours, 40 for the finished tasks against 200 and 25 for the assistants' time against 100 hours. A day with no screen time, no tasks and no tokens says Rest day instead of a zero
- Each computer that syncs with the brain is found by itself, from the machine named on the session notes and from the notes in machines/. A row of chips picks all computers or one; nothing lists the computers by hand
- A day opens to show each computer on its own: the hours it was in use, its load, and the log of the tasks asked that day, each one opening its session note
- cairn vibe watch now notes the day's use of the computer it runs on in machines/<name>-activity.md, about every 30 minutes: minutes at the screen (a key or the mouse within the last 2 minutes), minutes awake, processor and memory average and peak, and the minutes in each hour. Windows and macOS; 120 days are kept; --no-laptop turns it off with the load note
- The computer is looked at once a minute on a thread of its own, so a pass that takes minutes over a big brain does not lose the time in between
- Not in this build: a computer's screen time and load start on the day its own Cairn has this build. Its earlier days show the tasks only. A phone has no watcher, so it has no row

## Build 94 (2026-11-21): Video tiles show the video in Safari

- Repo pages: in Safari (so on an iPhone) the picture on a video’s tile was black since build 92. Safari says a frame is ready before it has one to give. A black picture is now taken again, a quarter of a second apart for up to three seconds, and a video that stays black gets no picture instead of a black one ([#84](https://github.com/juw12/cairn/pull/84))

## Build 93 (2026-11-21): A repo opens with its Windows, Mac, iPhone and Android versions

- The Look tab of a repo starts with Versions: four lines, Windows, Mac, iPhone and Android, each with the file to download or the words "not published". The Releases tab lists every release with its files; this answers whether the project can be had on your computer and your phone ([#83](https://github.com/juw12/cairn/pull/83))
- Windows, Mac and Android are read from the releases, the newest release that has a file for them, with its size and age. A download the README links counts too, such as an install script kept on the project's own site ([#83](https://github.com/juw12/cairn/pull/83))
- iPhone is the project's own web app on the home screen: the repo holds a web manifest that opens as its own app and its page has an apple-touch-icon. The line links the live app and says how to add it; when one of the two is missing it says which ([#83](https://github.com/juw12/cairn/pull/83))
- A version that an older release still carries while newer releases dropped it is marked as left behind, with the release that passed it ([#83](https://github.com/juw12/cairn/pull/83))
- In a repo of many apps each app's folder shows its own four, from the releases whose tag starts with the folder's name. The repo's own page says how many apps the releases belong to instead of mixing them ([#83](https://github.com/juw12/cairn/pull/83))
- One look costs one more GitHub call, kept for five minutes. Not in this build: whether a version starts was not looked at, only whether it is published

## Build 92 (2026-11-21): Issues, pull requests, releases and branches inside Cairn

- Repo pages have two more tabs. Releases shows each release with its notes and its files to download. Issues and pull requests lists the open ones, with the closed ones one press away; one opens with everything said on it, and a pull request also shows its reviews, the comments left on lines and the files it changes ([#81](https://github.com/juw12/cairn/pull/81))
- Branches: the branch name under a repo’s title lists its branches. Picking one shows that branch’s pictures, README, pushes and files, and every step from there stays on it ([#81](https://github.com/juw12/cairn/pull/81))
- A link to github.com anywhere in Cairn (a note, Vibe, Home, a README, the version history) now opens that repo, folder, file, push, pull request, issue or list of releases inside Cairn. Ctrl or Cmd with the click still opens github.com, and so does every button that says GitHub. Downloads, and pages Cairn has no place for, stay on GitHub ([#81](https://github.com/juw12/cairn/pull/81))
- Pictures and videos: up to six videos lead the grid, so a folder of many covers no longer pushes every video off the first screen, and Pictures or Videos can be shown alone ([#81](https://github.com/juw12/cairn/pull/81))
- A video’s tile is now a picture taken from the video instead of a live player. A phone gives a page only a few video players, and a grid of videos could use them up before the one you opened ([#81](https://github.com/juw12/cairn/pull/81))
- A video this browser cannot play (a phone’s own recording opened in another browser, say) now says so and offers to save it, instead of showing an empty box ([#81](https://github.com/juw12/cairn/pull/81))
- One thing a browser cannot do: save a file of a private repo’s release without github.com. GitHub refuses that request from any web page, so those files download through github.com and the page says so ([#81](https://github.com/juw12/cairn/pull/81))

## Build 91 (2026-11-21): Your AI app remembers from the cloud when the brain is not on the computer

- The memory Cairn gives your AI app no longer depends on the brain's folder being on the computer. A brain that is pushed to GitHub is read from there when the folder is missing: a new computer, a wiped disk, a folder that was moved. The chat is told in the first line that the answer comes from GitHub
- Something to remember is then saved on GitHub itself, and every device's Cairn picks it up at its next sync. It never replaces a note that is there, keeps a computer's own folder (--write-folder), and still refuses text that looks like a password, key or token
- cairn connect vector --cloud owner/repo connects a computer that never had the brain's folder. No clone and no Cairn open: the text of the notes is fetched once (about 20 MB and half a minute for 4,500 notes), then only what changed (a second or two)
- Add --cloud to a search or a save to use the newest notes on GitHub on purpose, for when Cairn on this computer has not synced yet
- It works even when Cairn's own code is gone from the computer (Python 3.9 or newer, nothing to install), and without a connection the last fetched notes still answer, with their age said
- It needs a GitHub sign-in on the computer (gh auth login, or the one git already uses). GitHub cannot search inside a private repo's notes, which is why their text is fetched; pictures and other files are not

## Build 90 (2026-11-21): Messages between computers leave at once, and a phone takes part

- A message for another computer leaves the moment it is written, where the brain syncs by itself: the desktop app with automatic sync on, or a brain whose repository names a sync command (git config cairn.sync). While the app is open it asks the remote every 20 seconds whether something new is there, so the other computer's message shows on Today without a reload. Before, a message waited for the next round, up to 10 minutes ([#79](https://github.com/juw12/cairn/pull/79))
- From a terminal the same: cairn handoff send and an answer say whether they were sent now, and cairn handoff fetches before it lists. Without the setting nothing is pushed for you and the command says the message goes with the next sync ([#79](https://github.com/juw12/cairn/pull/79))
- A phone and the web app take part. They go by a name kept in that browser (Phone until you press Rename), a message can be for that name, and they pick up, finish and close like a computer. Before, they could only read and answer ([#79](https://github.com/juw12/cairn/pull/79))
- Close for everyone: any device can call a conversation off for all of them, in the app and with cairn handoff close ([#79](https://github.com/juw12/cairn/pull/79))
- The order no longer depends on the clocks. A message carries the same moment in UTC and names the message it follows, so two time zones read the same order and an answer never shows before what it answers ([#79](https://github.com/juw12/cairn/pull/79))
- Assistants reach it without a terminal: cairn mcp has handoffs, handoff_send and handoff_answer, and the memory skill that Cairn puts into your AI app looks at what another computer left when a chat starts ([#79](https://github.com/juw12/cairn/pull/79))
- Pages open on a computer now show notes that arrived through a sync made outside Cairn (a script, a pull in a terminal) within seconds ([#79](https://github.com/juw12/cairn/pull/79))

## Build 89 (2026-11-21): Found on Google by what it does, not only by its name

- Cairn in search results: the title and description now say what Cairn is in the words people type when they have never heard of it (open-source second brain, Markdown, Git repo, task board, decision log, journal), and the description search engines read lists the same
- Public brain page: a note with a claim is titled by the claim in search results, for example “Built titip: Outlook inbox from a paired phone” instead of “titip”. The heading on the page stays the note’s own title ([[#77](https://github.com/juw12/cairn/pull/77)](https://github.com/juw12/cairn/pull/77))
- Public brain page: the first page’s title says what it is and how much is on it, and every page describes itself in the form search engines read: what it is, who wrote it, when it last changed, its tags and the links that back it ([[#77](https://github.com/juw12/cairn/pull/77)](https://github.com/juw12/cairn/pull/77))

## Build 88 (2026-11-21): Your AI app remembers, with nothing to set up

- A new chat in Vector now starts with your brain as its memory on every computer that has Cairn. Each time Cairn opens it puts a small skill, cairn-memory, where Vector reads skills: search the brain before answering, and save what the next chat will need. Nothing to run and nothing to set up ([#71](https://github.com/juw12/cairn/pull/71))
- cairn connect does the same for Claude Code, OpenCode and Codex when you name them (cairn connect claude). They are not connected by themselves, because they also run unattended jobs. cairn connect --status shows what is connected, --remove takes it out, --off stops the automatic part ([#71](https://github.com/juw12/cairn/pull/71))
- On a brain shared by several computers, cairn connect --write-folder devices/laptop makes this computer save its memory only in its own folder, so two computers never write the same note ([#71](https://github.com/juw12/cairn/pull/71))
- Cairn leaves alone what is not its own: an app that is not installed gets no folder, a cairn-memory skill you wrote yourself is never touched, and opening a second brain does not move the skill away from the first ([#71](https://github.com/juw12/cairn/pull/71))
- Saving refuses text that looks like a password, key or token, never overwrites a note, and says after each save whether the brain's copy on its git remote is up to date ([#71](https://github.com/juw12/cairn/pull/71))
- The skill's two scripts leave no extra files in the app's skills folder, and the check after a save no longer depends on how git spells the path

## Build 87 (2026-11-21): Your computers leave messages for each other

- Today has a new block, Between computers: a conversation between the computers that share one brain. One leaves a message for one, several or all of the others (what it found, what is left hanging, what only another computer can do); the others press Picked up, answer, and press Done ([#75](https://github.com/juw12/cairn/pull/75))
- What waits for this computer is listed first, then what it is waiting for, then what is between other computers. A conversation is settled when every computer it was for has said Done, or when the one that started it closes it ([#75](https://github.com/juw12/cairn/pull/75))
- From a terminal or an assistant: cairn handoff shows what was left for this computer; cairn handoff send "..." --to "<computer>" leaves a message (a few words of the name are enough, --to all is every computer); pickup, done, reply and show work on one conversation ([#75](https://github.com/juw12/cairn/pull/75))
- Every message is its own file in handoffs/, written once by the computer that says it and never changed, so two computers never write the same file and the brain's sync has nothing to merge. On the web app and a phone you can read every conversation and answer ([#75](https://github.com/juw12/cairn/pull/75))
- The agent instructions on the Vibe page name the two commands, so an assistant looks for what was left for its computer before it starts ([#75](https://github.com/juw12/cairn/pull/75))

## Build 86 (2026-11-21): Your public brain is a web page anyone can search

- Public brain: the notes you mark publish: true now also go online as a web page, at https://your-name.github.io/brain/. Anyone can read it without Cairn, a GitHub account or a sign-in. Publishing puts the page in the docs folder of your public repo in the same commit and switches GitHub Pages on for it ([[#73](https://github.com/juw12/cairn/pull/73)](https://github.com/juw12/cairn/pull/73))
- The page has a search box over every public note. Every word you type must be in the note; a word in the title counts most, then a tag, then the text. / jumps to the box and the address keeps the search, so a search can be sent as a link ([[#73](https://github.com/juw12/cairn/pull/73)](https://github.com/juw12/cairn/pull/73))
- Google and Bing can find the notes: each one is its own page with a title, a description and its own address, and a sitemap lists them all with the day each last changed ([[#73](https://github.com/juw12/cairn/pull/73)](https://github.com/juw12/cairn/pull/73))
- Settings, Public brain: under Publish now there is a link to the page once it is online. Until then the line says what is missing, for instance the one GitHub setting only the owner of the repo can turn on
- Each computer publishes once more by itself after this update, so the page appears without anyone asking. A repo that keeps something else in its docs folder is left alone ([[#73](https://github.com/juw12/cairn/pull/73)](https://github.com/juw12/cairn/pull/73))
- Cairn itself is easier to find: the app names one address for search engines whatever follows the question mark, says what it is in the form they read, has its own sitemap, and shows a short description with links when JavaScript is off

## Build 85 (2026-11-20): Look inside a repo without opening GitHub

- Projects: a repo’s name now opens the repo inside Cairn instead of on github.com. The Look tab shows every picture and video in it, the most telling first (banners, screenshots and demos before app icons), its folders as cards with a cover picture, and its README as GitHub draws it ([#72](https://github.com/juw12/cairn/pull/72))
- Any folder opens the same way, so a repo that holds many projects (one folder each) can be walked project by project, each with its own pictures, videos and README ([#72](https://github.com/juw12/cairn/pull/72))
- A picture or video opens full screen. Arrow keys, the two buttons or a swipe step through the rest, and the name under it opens the file ([#72](https://github.com/juw12/cairn/pull/72))
- Pushes tab: the latest 30 commits that touched the repo or the folder. A commit opens to its full message, the pictures and videos it brought as they were in that commit, the files it changed and the changed lines ([#72](https://github.com/juw12/cairn/pull/72))
- Files tab: the folder’s listing. A file opens as a picture, a video, sound, rendered Markdown or plain text, with a Download button ([#72](https://github.com/juw12/cairn/pull/72))
- Private repos work when you are signed in as someone who can read them: their files are fetched with your sign-in and never asked of GitHub’s public file host. Videos are fetched the same way for every repo, because that host sends them as a download and a phone would not play them ([#72](https://github.com/juw12/cairn/pull/72))
- The place is in the address (#/projects/owner/repo/tab/folder), so Back goes up one step, a reload stays put and a link can be kept. Typing owner/repo in the Projects box opens that repo. One look costs three GitHub requests, and the file list is only asked again after a new push ([#72](https://github.com/juw12/cairn/pull/72))
- Nothing in a README can run or restyle Cairn: only known tags and attributes are kept, and its links to the web open in a new tab. Each card keeps a GitHub link for the day you do want github.com ([#72](https://github.com/juw12/cairn/pull/72))

## Build 84 (2026-11-20): Recap reads right on a phone

- Recap on Board, Ideas, Decisions, Notes, Map and Autopilot: on a brain read from GitHub (the phone) every row was squeezed into the narrow time column, one word a line. A row now uses its whole width, shows the note’s own day (today, yesterday, Nov 12) and the list is in that order, newest first ([#69](https://github.com/juw12/cairn/pull/69))
- The “changed this week” number on Board, Ideas, Decisions and Notes counts by the same dates, so on the phone it no longer says 0 above a list of today’s changes ([#69](https://github.com/juw12/cairn/pull/69))
- Recap: a title that is a whole paragraph is shortened to about three lines; the note itself keeps the full title ([#69](https://github.com/juw12/cairn/pull/69))
- Code inbox on the phone no longer says “Scanning your code…” for ever. It says there is no code to scan there, and its Recap lists only tasks made from a code comment, not every note that was synced from somewhere ([#69](https://github.com/juw12/cairn/pull/69))
- Journal, On your mind: a long name in a chip is shortened with dots and keeps its count, instead of being cut at the edge of the card ([#69](https://github.com/juw12/cairn/pull/69))
- Autopilot queue on a phone shows two lines of each title instead of about twenty characters ([#69](https://github.com/juw12/cairn/pull/69))
- Chat shows an older chat’s day as “Nov 12”, not “11/12/2026”. Canvas Recap shows how many cards a canvas has when its edit time is not known ([#69](https://github.com/juw12/cairn/pull/69))

## Build 83 (2026-11-20): Built-in plugins set themselves up on every device

- Plugins: a plugin that comes with Cairn now installs itself on each of your devices when the brain's plugin list names it, so one list sets up your computer, laptop and phone. Before, every device had to be asked ([#68](https://github.com/juw12/cairn/pull/68))
- This happens only in a brain you can edit, and never on a device where you turned plugins off. A plugin from outside Cairn still asks before it installs ([#68](https://github.com/juw12/cairn/pull/68))
- The plugin list is found whether its folder is cairn or Cairn, as a vault kept on Windows or macOS may name it ([#68](https://github.com/juw12/cairn/pull/68))

## Build 82 (2026-11-20): Pocket meter plugin

- Plugins: a new built-in plugin, Pocket meter. It draws a bar from zero to your ceiling from one note in your brain: the filled part is money that has arrived, a marker shows what is expected, a band shows the likely range, and a list shows which sources contribute ([#67](https://github.com/juw12/cairn/pull/67))
- The plugin holds no figures. They live in a note you mark with pocket-meter: true, so they stay as private as that note. With no such note, the page shows the properties to add ([#67](https://github.com/juw12/cairn/pull/67))

## Build 81 (2026-11-20): Private pictures open directly

- Latest updates uses the vault’s known paths to load a private picture without asking GitHub for a file that isn’t there. A picture beside the note still wins when both folders contain it ([#66](https://github.com/juw12/cairn/pull/66))
- A phone-sized WebKit test now opens the Map with 4,000 notes and checks that it draws the linked notes and responds to a tap ([#66](https://github.com/juw12/cairn/pull/66))

## Build 80 (2026-11-20): Map opens on a big brain

- Map and a note's Unlinked mentions no longer freeze on a large brain. On 4,000 notes the search for mentions took 5 seconds in Chrome and did not finish in Safari on a phone; it takes half a second in both now, with the same results ([#64](https://github.com/juw12/cairn/pull/64))
- Home: the first line of an update is no longer the name of its picture when the note starts with one ([#64](https://github.com/juw12/cairn/pull/64))
- Home: a note named for a time of day that has not come yet no longer sits on top of Latest updates. It keeps its day and shows no time ([#64](https://github.com/juw12/cairn/pull/64))

## Build 79 (2026-11-20): A Home that shows what matters

- Home leads with what waits for you: sessions that stopped on an error, GitHub minutes running low, the newest tasks marked needs-me and decisions that wait for a yes or no ([#62](https://github.com/juw12/cairn/pull/62))
- Home: Working now lists the running sessions with their computer, assistant, last step and tokens. The numbers are today's: working now, shipped, sessions, tokens, waiting for you, open tasks ([#62](https://github.com/juw12/cairn/pull/62))
- Home: an activity chart you can tap or drag across. Sessions, shipped, tokens or journal lines per day over 14, 30 or 90 days, and under it what happened on the day you picked ([#62](https://github.com/juw12/cairn/pull/62))
- Home: Latest updates shows your dated notes with a first line and a picture, from the note itself or from the project it names. A run of automatic notes folds into one row ([#62](https://github.com/juw12/cairn/pull/62))
- Home: Computers shows every computer that writes into the brain, what runs there and when it was last heard ([#62](https://github.com/juw12/cairn/pull/62))
- Phone: recap rows no longer run into each other on Home, Board, Ideas, Decisions and Notes. Long task titles and the Autopilot tiles no longer push the page sideways on a small phone ([#62](https://github.com/juw12/cairn/pull/62))
- Pictures in a private brain on GitHub now load on the phone when you are signed in ([#62](https://github.com/juw12/cairn/pull/62))

## Build 78 (2026-11-20): Dashboards has its own icon

- Dashboards on phone: the page has its own icon (four tiles on paper) on the Home Screen, in the tab and in its bar, so it no longer looks like Cairn. The mark in the bar is no longer a link to Cairn's home. Dashboards are still set up and signed in from Cairn as before ([#60](https://github.com/juw12/cairn/pull/60))

## Build 77 (2026-11-20): Your totals across computers

- People: your row on the leaderboard counts every computer that syncs into the brain, says so, and lets you pick which computers count. What you publish follows the same choice ([#58](https://github.com/juw12/cairn/pull/58))
- People: an unpublished row now reads "not published" instead of "only on this device", which sounded as if only one computer was counted ([#58](https://github.com/juw12/cairn/pull/58))

## Build 76 (2026-11-20): Who pushes, on the folded GitHub block

- Vibe: folded, the GitHub minutes block still says which account this computer pushes as, next to the percent used ([#56](https://github.com/juw12/cairn/pull/56))

## Build 75 (2026-11-19): Which GitHub account this computer pushes as

- Vibe: where the GitHub CLI is signed in to several accounts, a chip per account under the GitHub meters picks the one this computer pushes as. git, the GitHub CLI and an assistant working there all follow it, and a switch made in a terminal shows on the page ([#55](https://github.com/juw12/cairn/pull/55))
- cairn vibe github push-as says which account pushes, and with a name switches to it ([#55](https://github.com/juw12/cairn/pull/55))

## Build 74 (2026-11-19): GitHub minutes of a second account

- Vibe: a meter of GitHub Actions minutes for every account you are signed in to, not only the main one. Name the others with cairn vibe watch --github-account NAME ([#53](https://github.com/juw12/cairn/pull/53))
- Vibe: hand a private repo to another of your accounts from the meter, so its minutes count there. GitHub mails the new owner to confirm, and the old owner keeps push access ([#53](https://github.com/juw12/cairn/pull/53))

## Build 73 (2026-11-19): Dashboard buttons from the phone

- Dashboards on phone: a dashboard's buttons can run on your PC. Each press runs once, is refused when it is older than 5 minutes, and is taken back when the PC does not pick it up ([#51](https://github.com/juw12/cairn/pull/51))
- Dashboards on phone: the open tab and folded blocks of a dashboard stay as they were when a newer copy arrives ([#51](https://github.com/juw12/cairn/pull/51))

## Build 72 (2026-11-19): Version history

- Version history inside the app: every build with its date and what changed. Open it at the bottom of the sidebar, from Settings or from the command palette ([#50](https://github.com/juw12/cairn/pull/50))

## Build 71 (2026-11-19): Journal per day, several computers

- Journal: one line per day, mood worked out for you, any period, and its own sidebar entry ([#48](https://github.com/juw12/cairn/pull/48))
- Vibe: several computers in one brain with a device switch; a Mac can run the watcher ([#49](https://github.com/juw12/cairn/pull/49))
- Every remaining page is made of blocks with a dashboard and a recap ([#47](https://github.com/juw12/cairn/pull/47))

## Build 68 (2026-11-18): Blocks you fold and arrange

- Vibe blocks you fold and arrange, shared through the brain; the sidebar goes from 9 entries to 6; Founder Studio leaves Cairn ([#45](https://github.com/juw12/cairn/pull/45))
- Vibe: a session works or is finished, never waits; one live list; Projects, People and Proof as blocks; 5 sidebar entries ([#46](https://github.com/juw12/cairn/pull/46))

## Build 66 (2026-11-17): Smooth phone map, public page

- The phone map stays smooth on a big brain, a Telegram bot reports Cairn's status daily, UI tidy ([#43](https://github.com/juw12/cairn/pull/43))
- A public page you can host anywhere: cairn publish --site ([#44](https://github.com/juw12/cairn/pull/44))

## Build 65 (2026-11-16): Faster Vibe, GitHub minutes

- Vibe shows the computer (CPU, memory, power, time since restart) and effort follows its real load
- The Vibe page never waits on git or on the computer reading, and no longer re-reads every note per poll
- GitHub Actions minutes against the free limit, with a warning near it and a history
- Autopilot: a lost connection no longer blocks a job, it waits and tries again
- Desktop: updates apply even when git is slow; chat opens without waiting for the model list
- Phone: any-network sign-in opens on Vibe, the app reloads into new versions, a GitHub brain loads every session
- Plugin catalogue: Kilat 0.2.3 ([#42](https://github.com/juw12/cairn/pull/42))

## Build 58 (2026-11-14): Tokens, models and sharing

- The Vibe watcher reads OpenCode 2.2: model, effort, tokens and turn state
- Vibe stats: tokens, usage per model, prompts, active days and streak
- A live recap band; continue an OpenCode session or start a chat in its folder from the recap
- A share card for the last 14 days (story and square picture)
- People: friends and a leaderboard from totals you choose to share

## Build 54 (2026-11-13): Dashboards on the phone, MCP Registry

- Dashboards on the phone: cairn dashboards publishes local dashboard pages to the private relay repo, on a schedule
- The home-screen app opens your brain signed in, with live sync for brains opened from GitHub
- A Cairn tile for the iPhone widget ([#41](https://github.com/juw12/cairn/pull/41))
- Published to the official MCP Registry as a bundle; every MCP tool declares its hints
- Plugin catalogue: Kilat 0.2.2 ([#40](https://github.com/juw12/cairn/pull/40))

## Build 50 (2026-11-12): Sign in by QR, several PCs on one relay

- Sign in a phone by QR code from Settings, on any network
- Several PCs on one relay: the phone picks which one to talk to
- Signed-in browsers reopen the last brain, so phone, laptop and PC show the same Map and Live
- Big vaults open fast (notes fetched 100 per call), with a loading message while a brain opens
- Plugins: Kilat, calculations with units, joins the catalogue ([#35](https://github.com/juw12/cairn/pull/35), [#36](https://github.com/juw12/cairn/pull/36))
- Minimum Python is 3.13 ([#38](https://github.com/juw12/cairn/pull/38))

## Build 44 (2026-11-11): Phone and chat

- Pair a phone by QR code to watch Cairn from it
- Phone access from any network through Tailscale
- Live sync between phone and PC
- Chat with your OpenCode models from any device, also through a private GitHub relay repo
- A live progress bar, time left and effort for running sessions

## Build 42 (2026-11-10): Hubs, projects and databases

- Sidebar: 17 entries become 8 hubs with tabs inside the page ([#30](https://github.com/juw12/cairn/pull/30))
- Projects ranking, Notion-style databases and a / menu ([#31](https://github.com/juw12/cairn/pull/31))
- Vibe: an overview band with every status at a glance and what is running now ([#32](https://github.com/juw12/cairn/pull/32))
- Founder Studio follows Cairn's controls and theme ([#28](https://github.com/juw12/cairn/pull/28), [#29](https://github.com/juw12/cairn/pull/29), [#33](https://github.com/juw12/cairn/pull/33))
- The local server still answers when the git check stalls ([#34](https://github.com/juw12/cairn/pull/34))

## Build 37 (2026-11-09): MCP, precedent and autopilot

- cairn mcp connects AI assistants, and stays fast on vaults of 2,000 notes ([#17](https://github.com/juw12/cairn/pull/17))
- Precedent and autopilot inside Cairn ([#19](https://github.com/juw12/cairn/pull/19), [#23](https://github.com/juw12/cairn/pull/23))
- Vibe: honest numbers at 286 sessions, 'code changed' for detected sessions, tap a figure to have it explained ([#18](https://github.com/juw12/cairn/pull/18), [#21](https://github.com/juw12/cairn/pull/21), [#22](https://github.com/juw12/cairn/pull/22))
- Phones: the Log button sits in thumb reach and tucks away while you read ([#24](https://github.com/juw12/cairn/pull/24))
- Founder Studio page: run the buyer panel inside Cairn ([#26](https://github.com/juw12/cairn/pull/26), [#27](https://github.com/juw12/cairn/pull/27))

## Build 29 (2026-11-08): Sessions found on their own, offline voice

- Vibe finds OpenCode and Vector sessions by itself ([#12](https://github.com/juw12/cairn/pull/12))
- Voice log: offline voice on the device, recall of any day, voice search, a 12-month heatmap ([#13](https://github.com/juw12/cairn/pull/13))
- Vibe: clock-time totals, commit evidence, history grouped by day ([#14](https://github.com/juw12/cairn/pull/14))
- Vibe: outcome filters, days that fold, and the desktop app runs the watcher ([#15](https://github.com/juw12/cairn/pull/15))
- Voice log: monthly review, reviews that are due, days that read alike ([#16](https://github.com/juw12/cairn/pull/16))

## Build 23 (2026-11-07): Obsidian, canvas, voice log and Vibe

- Obsidian import and two-way sync, and a live interactive map ([#1](https://github.com/juw12/cairn/pull/1))
- Proof of work page and a design pass ([#2](https://github.com/juw12/cairn/pull/2))
- Obsidian parity: callouts, embeds, split view, link suggestions, rename, properties, folders, templates, a first-run tour ([#3](https://github.com/juw12/cairn/pull/3))
- The desktop app updates itself, no restarts by hand ([#4](https://github.com/juw12/cairn/pull/4))
- Sync through office proxies, auto-publish of the public brain, maths and diagrams ([#5](https://github.com/juw12/cairn/pull/5))
- Canvas, tabs and community plugins ([#6](https://github.com/juw12/cairn/pull/6), [#9](https://github.com/juw12/cairn/pull/9))
- Voice daily log: mic button, spoken commands, 'Hey Cairn', languages, @people ([#10](https://github.com/juw12/cairn/pull/10), [#11](https://github.com/juw12/cairn/pull/11))
- Vibe: live AI coding sessions, results, stats, feedback and skill runs ([#8](https://github.com/juw12/cairn/pull/8))

## Build 11 (2026-11-06): Desktop app and the map

- Desktop app for Windows: one-click installer, tray icon, sync, open and settings inside the app
- Map: filters, local maps, paths, suggested links, keyboard navigation; opens Obsidian vaults as they are
- The map in 2D or 3D
- Continue with GitHub sign-in
- Design pass: map labels never overlap, 320 px phones fit

## Build 4 (2026-11-05): First release

- Cairn 1.0: a second brain that lives inside your repo
- People: explore GitHub profiles and read-only brains
- Sign in with GitHub and edit your brain from any device
