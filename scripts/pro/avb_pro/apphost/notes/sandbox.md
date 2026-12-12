
## Your shell (inspection only)
Besides the `computer` tool you have a shell and file tools on the same machine, as a separate user without a desktop.
Use them only to **look**: list and read files, read the brief, `ffprobe` the task media in `{MEDIA_DIR}` and your own render in
the output folder, keep notes in your working folder, and take extra screenshots with `avbp-shot shots\NN.png`. To look at an image file
(a frame or contact sheet you made, or such a screenshot), open it with the `view_image` tool. If the editing
app crashes or hangs, run `avbp-relaunch` (it restarts the app at its start screen; then open your project again).
The shell has internet access: you may install analysis tools (`python -m pip install <pkg>` installs into your own folder) and
download models, for example a speech-to-text model to transcribe the task audio. The cloud metadata server, local services on
this machine and other machines on the internal network are blocked.
Every edit, save, export and render must be done **in the editing app through the `computer` tool**. Not allowed, and any attempt
voids the run even if it fails: writing or editing a project file (`.drp`, `.drt`, `.db`, `.prproj`, timeline or subtitle files)
with a script or the file tools; making or converting media outside the app (ffmpeg, Python, ...) and bringing it into the edit;
rendering outside the app or writing anything into the output folders; the app's scripting (Console, Scripts menu, `fuscript`,
ExtendScript); driving the desktop or the screen server from the shell; reading credentials or the environment's keys; reaching
the cloud metadata server, local services on this machine or other internal machines. Your working folder is not visible to the
editing app.
