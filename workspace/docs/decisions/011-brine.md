# Brine client ownership

Enroll brine as a client-only profile project with a separate build adapter. This gives the three managed Modrinth clients, Ultimate Selection and supported test exports matching artifacts while preserving the gameplay projects' existing qualification checks. Brine owns client and host behavior. Workbench owns the release handoff and backup of personal pins. The personal overlay remains responsible for recovery after a CurseForge pack refresh. See the [deployment contract](../brine.md).

The per-user tasks run installed scripts from published local main and keep credentials out of archives. A busy game or a modified pin defers the handoff. A failed target leaves the last successful host revision selected and the next check retries. Modrinth may queue a replacement while a jar is locked. Upgrade checks cannot make a running Minecraft client reload a jar.

Additional profiles such as Riverside use an explicit per-user profile list shared by the installer and listener. Read the installed loader and game version from the launcher. Avoid unsolicited discovery of other worlds or activation by a downloaded pack. A registration change can deploy against the same published revision and must refresh the running listener.
