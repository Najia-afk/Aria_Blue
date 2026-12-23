# aria-community

Support level: advanced compatibility (specialist use)

Notes about people of a community, what they did, and campaigns.

## Worth knowing
- `track_member`, `record_engagement` and `create_campaign` each leave one activity row. The lists themselves live in
  memory until the API restarts, so `get_community_health` and `identify_champions` count since then only.
- A campaign is a note: nothing runs from it. When it is work, a ticket holds it better.
- `get_growth_strategies` and `generate_content_calendar` answer from a fixed list.
- What readers of your posts said is not here: it is on the Social page and in your semantic memory (category `social`).
