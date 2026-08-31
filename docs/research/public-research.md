# public_research_v1

Second publish contract next to `dwcs_dashboard`. This one is for the public
Fight Surface site.

It emits probabilities, rolling rates, book implied odds, and an append-only
snapshot archive. It does **not** emit picks, Kelly, confirmed-value,
price-target, or no-bet fields.

```bash
mma-model research publish --output output/research
mma-model research grade --output output/research --snapshot-id snap-...
```

`snapshots/<id>/card.json` is written once. `grade` only adds
`snapshots/<id>/grades.json` and updates `archive-index.json`.
