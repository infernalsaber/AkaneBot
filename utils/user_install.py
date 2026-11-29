"""Install scopes for global commands: lightbulb 2 (pinned to hikari 2.1) can't declare them, so they're patched on after a sync"""

import logging

import lightbulb as lb
from hikari.internal import routes

# Discord's integration types: 0 = server install, 1 = user install
INTEGRATION_TYPES = [0, 1]
# They need the bot in the server, so they'd fail from a user install
SERVER_INSTALL_ONLY = {"inrole", "emote"}
# Discord's interaction contexts: 0 = servers, 1 = DMs with the bot, 2 = group DMs and DMs between other users
ALL_CONTEXTS, SERVER_CONTEXT = [0, 1, 2], [0]

log = logging.getLogger(__name__)


async def allow_user_installs(bot: lb.BotApp) -> None:
    """Patch user installs onto global commands missing them (bar SERVER_INSTALL_ONLY); lightbulb's sync ignores these fields, so they stick"""
    application = bot.application or await bot.rest.fetch_application()
    # Private API: hikari 2.1 has no public way to send these fields
    request = bot.rest._request

    app_info = await request(routes.GET_MY_APPLICATION.compile())
    if "1" not in (app_info.get("integration_types_config") or {}):
        log.warning("User install is off for this app: enable it in the Developer Portal under Installation")

    patched = 0
    for command in await request(routes.GET_APPLICATION_COMMANDS.compile(application=application.id)):
        integration_types = [0] if command["name"] in SERVER_INSTALL_ONLY else INTEGRATION_TYPES
        contexts = ALL_CONTEXTS if command.get("dm_permission", True) else SERVER_CONTEXT
        if sorted(command.get("integration_types") or []) == integration_types and sorted(command.get("contexts") or []) == contexts:
            continue
        route = routes.PATCH_APPLICATION_COMMAND.compile(application=application.id, command=command["id"])
        await request(route, json={"integration_types": integration_types, "contexts": contexts})
        patched += 1
    log.info(f"User installs: patched {patched} global command(s)")
