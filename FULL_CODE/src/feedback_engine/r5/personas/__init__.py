"""Role-based sign-in and persona dashboards for the Feedback Engine (behind ``ENABLE_PERSONAS``, off by default).

Layers, each usable without Streamlit except ``ui``:

* ``config``  settings in ``configs/r5/personas.json`` (session lengths, lock-out, HR-sensitive issue types,
  store designations) and the feature flags read from the environment;
* ``roles``   the six roles, what each may open and do, and the signed-in ``User``;
* ``auth``    scrypt password hashing (standard library);
* ``store``   SQLite tables for users, sessions, work items, reroute requests and the audit log, in the
  git-ignored workspace (additive migrations only);
* ``policy``  the access layer: every frame a persona page receives is scoped here first;
* ``seed``    demo users, one per role, named by designation (demo data only);
* ``ui``      the sign-in page, the persona dashboards and the navigation shell.

With the flag off the app imports only ``config`` (to read the flag) and behaves exactly as before.
"""
