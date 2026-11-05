# linkedin-content

Plans and writes one author's LinkedIn posts in Claude Cowork, from his own LinkedIn folder (his rules, facts, brand, Radar digests and journal live there, never in this plugin). Every choice is a page beside the chat: three options, the recommended one first, comments on any word or any part of a visual sent straight to Claude. A separate critic agent scores every draft and a separate fact-check agent opens every source; each claim on the page shows the source's own sentence and who checked it. It never posts, comments or opens LinkedIn, and a hook blocks any attempt.

Commands (type `/` in Cowork): `/linkedin-content:setup` (your folders, Granola, and what it still needs from you), `/linkedin-content:week` (this week and the next step), `/linkedin-content:plan`, `/linkedin-content:next`, `/linkedin-content:page` (show the page again), `/linkedin-content:story` (give a story any time), `/linkedin-content:learn`. Plain words work too: "plan next week", "next post".

Connector: Granola (Customize, Connectors, Granola, Connect), for stories and coaching notes from your meetings.

Install once: in Cowork, Customize, Plugins, add the marketplace `m2moiz/linkedin-content`, install linkedin-content. New versions arrive by themselves. Then say "set me up". In Claude Code: `/plugin install linkedin-content --marketplace m2moiz/linkedin-content`.
