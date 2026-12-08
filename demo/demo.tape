# Veilkeep in under 60 seconds: the work/private split, tokenising and write_for_real.
# Uses the FAKE example persona copied to a temp folder (demo/setup.sh); never a real config.
#
# Render from the repo root:  vhs demo/demo.tape   (writes demo/veilkeep-demo.gif)

Output demo/veilkeep-demo.gif

Require bash
Set Shell bash
Set FontSize 16
Set Width 1100
Set Height 560
Set Padding 20
Set Framerate 12
Set TypingSpeed 35ms
Set Theme "Catppuccin Mocha"

Hide
Type "export PS1='$ ' HISTFILE=/dev/null TMPDIR=/tmp && source demo/setup.sh && clear"
Enter
Sleep 1500ms
Show

Type "# A personal app (say, Claude Desktop) reads a private topic:"
Enter
Type "vk read family"
Enter
Sleep 4s

Type "# A work app (say, Cursor at the office) gets veilkeep-work-mcp. No private topics:"
Enter
Type "vk --work read family"
Enter
Sleep 4s

Type "clear"
Enter
Type "# Saving a fact with a real name. The name becomes a placeholder:"
Enter
Type `vk remember family "Robin Example's birthday is 12 May"`
Enter
Sleep 3s
Type "grep birthday data/topics/family.md    # what is stored and synced"
Enter
Sleep 3s
Type "grep Robin vault/tokens.yaml           # the real name stays in the local vault"
Enter
Sleep 4s

Type "clear"
Enter
Type "# Writing to a real person: the app only ever sends placeholders..."
Enter
Type `vk write "Happy birthday {{PARTNER}}! Love, {{CHILD_1}}" card`
Enter
Sleep 3s
Type "cat state/outbox/card.txt; echo    # ...and Veilkeep fills them in on your machine"
Enter
Sleep 5s
