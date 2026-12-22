---
name: interface-taste
description: My taste for interfaces and product copy - what I keep correcting. Use when writing copy, designing or reviewing a screen, and before handing over any interface change.
---

# Interface taste

Each line is a correction I have made many times. Check your screen against every line before handing it over. The project's own rules win if they disagree. Numbers are stable: a removed line leaves a gap.

## Copy
1. Short, clear text written for the person using the product. No repetition, no AI tone. A setting is understood without reading its description; if it needs one, change the name, control or structure.
2. Remove descriptions, labels and text that repeat what is already visible.
   Each action appears once per screen (one "Test" button, not one per section), and a panel title never repeats the tab or step that opened it.
3. Summaries and activity tell what happened and why in a few lines, like a story, not a log.
4. Menu, button and field names are clear and identical across sections.
5. Sample data is rich and believable. Invented content, in English.
33. A title and its description each make sense alone; neither continues the other. Bad: "Export the report" / "As a spreadsheet, every Monday."
34. A tooltip is one short sentence, 4 lines at most, never a list or a paragraph.

## Structure
6. Equivalent sections use the same pattern, actions and code. A piece used in several places is one component, not copies. Fix one, fix all.
8. Most important first (summary and state), detail after, grouped by topic in collapsibles that open on request.
9. Design the empty case and the one-item case too.
10. The parts of one item are tabs on its page, not subpages or panels on top. Settings use a left menu. Never a tab bar with only one tab, and never several tab bars on one page.
24. One page, one purpose: everything on it serves one task, and what serves another task gets its own page or section. What may share a page depends on the use case. Why: each extra job hides the one the person came for.
25. Panels and dialogs on top are only for a final detail. If it may ever need another level, give it its own page. Why: once something floats, there is no depth left.
26. Creating something asks for the minimum first, with few ways in; the product looks up and fills the rest. Why: someone who came to add one thing should not land in a catalogue.
27. Information to read goes in one narrow column, with a table of contents when long. Tables to compare keep full width, edge to edge; a block of settings fields stays under 900 px.
28. Before inventing a layout, look for the pattern the product already has and reuse it.
32. Something that stays fixed on scroll (plan, summary, bar, notice) can be folded when taller than 200 px; if several fixed ones add up to over 500 px, unfix what does not need to stay. Check it unfolded, not only folded.
35. No back arrow: the breadcrumb shows where the item lives, not the path you took (a project shows Projects > project even if you opened it from a notification); every level clickable, shortened to "…" only when it does not fit.
36. Every button, link, row or tab leads to something real, never a blank screen or the home page.
37. A side menu has few entries, in groups; when it grows, categories become filters or folders inside the page. Menus never show counters ("Reports 5"); to flag attention use an alert dot.
38. Long settings with decisions that depend on each other go in numbered steps or separate sections, not one long strip.

## Visual
12. Simplify: no shadows, borders, icons or tags that are not understood at a glance. On one surface a box is enough to group.
13. An element between dividers or visible blocks has the same space above and below.
15. At most one box inside another; never three levels.
16. A side panel slides in from its side; a full screen opens instantly, with no slide.
40. Nothing cut off, nothing drawn over something else, no sideways scroll, no two divider lines on top of each other.
41. An image inside an avatar or frame, a logo above all, keeps a margin from the edges.

## Design system
18. States, categories and any closed list of values are always design system tags, never mixed with loose text or left as an icon alone. Add an icon or colour when it helps to recognise them.
20. One control per decision, the same one everywhere: on or off, a switch; 3 options or fewer, shown (cards if each needs a description, radio if not); more, or picking items, a design system select with search when long and the picks as tags. Feedback after an action is the design system toast.
21. To group or filter, use the data table's filters and views, not hand-made chips. Its views may show counts ("All 5, Spain 4").
22. Actions are design system buttons, not links.
23. An ordinal value uses its icon, not text alone.
29. Columns follow the goal of the view; to work through items, the columns needed to work through the items. A column almost always empty or 0 is grouped with another or moved into the status column.
30. One choice, one control: not a selector plus a separate table for the same thing.
31. Sensitive actions sit apart from the rest. What cannot be undone is confirmed in a second step, not with a permanent alert; delete or remove always in the design system's critical alert, deactivate or pause need none.
43. Design system first: check what it offers (types and on screen) and show how it looks with that before building anything else. A piece it lacks lives in one place and is noted as a candidate for it: what it solves and why the design system is not enough.
44. Lists and tables are the design system's data table with search, filters and views: list format for things you configure, table for data compared across columns. Several items with the same action get row checkboxes and bulk actions.
45. Status tags use the design system's colours, one per meaning: red blocked or failed, orange at risk or waiting, green done, blue in progress or info, grey closed or draft. Shades of one meaning may repeat a colour; statuses of different meaning in one table never all look alike.
46. A clickable card, row or group is clickable as a whole, reacts on hover, does one thing, is at least 16 px each way, and exists only if what it opens adds something.
47. Each screen, or open dialog, has one main step, in a red button. A button built into a design system component, such as a list's add button, may live beside it. Other important actions are black, and only when a red one is in view. Colour says how important the action is, so it does not change with the state of the screen. Approve and Reject are both secondary unless the product suggests one of them.
48. Forms: one field per row; two only when they are one piece of data split in two (first and last name, amount and currency, date and time). A one-field choice is made in the view, not in a dialog.
49. When something changed has to be saved, it is clear how: a save button, or autosave with a visible sign. Filtering, sorting or switching tabs saves nothing and needs no sign.
50. A setting that turns on and off is a card with a switch; when off only the switch changes, the card stays white, never grey.
51. Every panel and dialog closes with a visible X and with Escape; with two open, Escape closes the front one. Stacked avatars and "+N" show who they are on hover.
53. A person shown as an entity (author, owner) or in a column has avatar and name together through the design system's own piece. Never an avatar and text placed side by side by hand.

## Bad and good
- Bad: a card titled "Projects" with the subtitle "Here you can see your projects". Good: the title alone.
- Bad: a hand-made table with custom chips to filter. Good: the design system's data table with its filters and views.
- Bad: "Your changes have been successfully saved to the system." Good: "Changes saved."
