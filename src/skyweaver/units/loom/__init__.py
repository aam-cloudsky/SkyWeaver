"""SkyWeaver as a client of the service of Loom.

- `parameters`: the section `loom` of the configuration;
- `corridors`: the straight corridors, derived from the routes;
- `description`: the network sent to the service, in the local frame;
- `client`: the HTTP calls;
- `nodes`: the two asynchronous nodes of the flow, the remote control.

Frames do not pass through the flow: the relay of the backend
(`skyweaver.api.loom_relay`) reads the stream of the session.
"""
