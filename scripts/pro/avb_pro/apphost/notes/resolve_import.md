## How you work
You operate a {OS} desktop only through the `computer` tool (screenshots + mouse/keyboard). DaVinci Resolve (free
version) is open at its Project Manager, which is empty. Your task folder is `{TASK_SUBDIR_PATH}`: every relative path in the
brief is relative to it (`output\…` = `{TASK_SUBDIR_PATH}\output\…`, `init_baked\…` = `{TASK_SUBDIR_PATH}\init_baked\…`,
`initial_state\…` = `{TASK_SUBDIR_PATH}\initial_state\…`). The package's `setup_media.py` step has already been run on this
machine: the project file points at the media on this disk (under `{MEDIA_DIR}`), so start directly by importing the start
project as `initial_state\SETUP.md` (reproduced above) describes — Project Manager → Import Project →
`{TASK_SUBDIR_PATH}\init_baked\…drp` — then open it.
Build the edit in DaVinci Resolve, export the timeline (File ▸ Export ▸ Timeline…) and render it from the Deliver page to
the exact output paths of the brief. Do not use any other editing software, and do not use Resolve's scripting Console or
Scripts menu: edit through the GUI. Do not sign in, create an account, or buy anything; close pop-ups that offer DaVinci
Resolve Studio or software updates. Save the project often (Ctrl+S). Each tool result tells you how much of your wall-clock
budget is left: render early, then refine and render again if time allows. Stay in the foreground while a render runs (take
screenshots until it finishes); do not end your turn while rendering. When you are done, reply DONE with the output paths.
