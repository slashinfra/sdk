# Code playground

A Replit-style editor: a textarea and a Run button, with Python running in a VM instead of on your server. The page writes `/home/user/main.py` and streams `python3 /home/user/main.py` itself, so there is no proxy and no code execution anywhere near your backend. A hosted playground would add a container per session, a queue and a log socket.

The page holds two 15-minute grants from `/api`, each admitting exactly one request shape: one may `PUT /home/user/main.py`, the other may `POST /usr/bin/python3` only with the argument `/home/user/main.py`. It cannot read files, run other programs or change the file's arguments, so handing both to a browser gives away a single-file interpreter.

```sh
export SI_API_KEY=si_key_...
uv run 03-code-playground/server.py       # Python; or: bun 03-code-playground/server.ts
# open http://localhost:3000
```

```text
7.25
[exit 0]
```

See [grants](https://slashinfra.com/docs/platform/grants) and [commands and jobs](https://slashinfra.com/docs/platform/commands-and-jobs).
