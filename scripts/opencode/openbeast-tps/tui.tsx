// OpenBeast tok/s for OpenCode 2.x: the generation speed of the local model
// in the session sidebar ("Speed") and in the prompt footer, where OpenCode
// itself shows only context and cost. Installed and registered in cli.json by
// scripts/lib/client_rigs.py (sync_tps_plugin); docs/BEAST_SLOT.md "tok/s".
// Turn it off by adding "-openbeast.tps" to "plugins" in cli.json.
import { Plugin } from "@opencode/plugin/tui"
import { fmt, stats } from "./tps.js"

export default Plugin.define({
  id: "openbeast.tps",
  setup(context) {
    const s = (sessionID?: string) =>
      sessionID ? stats(context.data.session.message.list(sessionID) ?? []) : stats([])
    const muted = () => context.theme.text.muted
    const base = () => context.theme.text.base

    context.ui.slot({
      append: "sidebar.content",
      render: (props: { sessionID?: string }) => {
        const v = () => s(props.sessionID)
        return (
          <box>
            {v().replies > 0 ? (
              <>
                <text fg={base()}>
                  <b>Speed</b>
                </text>
                {v().turn !== undefined ? <text fg={muted()}>{fmt(v().turn)} tok/s last turn</text> : null}
                {v().session !== undefined ? <text fg={muted()}>{fmt(v().session)} tok/s session</text> : null}
                {v().ttft !== undefined ? <text fg={muted()}>{v().ttft.toFixed(1)}s to first token</text> : null}
              </>
            ) : null}
          </box>
        )
      },
    })

    context.ui.slot({
      append: "prompt.footer.status",
      render: (props: { sessionID?: string }) => {
        const r = () => s(props.sessionID).turn
        return <>{r() !== undefined ? <text fg={muted()}>{fmt(r())} tok/s</text> : null}</>
      },
    })
  },
})
