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
        // One stats() pass per update: every line reads the same snapshot.
        // (Each line calling the accessor walked the whole session's
        // messages again, four times per sidebar render.)
        const view = () => {
          const st = s(props.sessionID)
          if (st.replies <= 0) return null
          return (
            <>
              <text fg={base()}>
                <b>Speed</b>
              </text>
              {st.turn !== undefined ? <text fg={muted()}>{fmt(st.turn)} tok/s last turn</text> : null}
              {st.session !== undefined ? <text fg={muted()}>{fmt(st.session)} tok/s session</text> : null}
              {st.ttft !== undefined ? <text fg={muted()}>{st.ttft.toFixed(1)}s to first token (last turn)</text> : null}
            </>
          )
        }
        return <box>{view()}</box>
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
