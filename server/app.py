"""The OpenEnv server: `uvicorn server.app:app`. Needs E2B_API_KEY when an episode starts."""

import os

from openenv.core.env_server import create_app

from repairgym.openenv_env import RepairAction, RepairObservation, RepairState, server_env

app = create_app(
    server_env,
    RepairAction,
    RepairObservation,
    state_cls=RepairState,
    env_name="repairgym",
    # Every session holds a paid sandbox, so one at a time unless asked otherwise.
    max_concurrent_envs=int(os.environ.get("REPAIRGYM_MAX_SESSIONS", "1")),
)


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
