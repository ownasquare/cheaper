'use strict';

const providerPrices = require('./provider_prices');
const fs = require('fs');
const os = require('os');
const path = require('path');
// Authoritative per-model price catalog.
//
// Every number here is public list price in USD per 1M tokens, transcribed from the
// provider's own pricing page on the date in CATALOG_AS_OF. Nothing in this file is
// interpolated, averaged, or inferred from a sibling model: if a provider does not
// publish a rate, the field is absent and the model prices as unknown rather than
// guessing. That is the whole point of the file — `peek` reports real dollars, so a
// wrong rate here is a wrong number in front of the user.
//
// Sources (re-verify all of them when bumping CATALOG_AS_OF):
//   Anthropic  https://platform.claude.com/docs/en/about-claude/models/overview
//              https://platform.claude.com/docs/en/about-claude/pricing  (cache + fast mode)
//   OpenAI     https://developers.openai.com/api/docs/pricing
//   Google     https://ai.google.dev/gemini-api/docs/pricing
//   xAI        https://docs.x.ai/developers/models
//   DeepSeek   https://api-docs.deepseek.com/quick_start/pricing
//   Mistral    https://docs.mistral.ai/models/
//
// The 2026-09-09 update re-read the current official OpenAI, Anthropic, Google, xAI,
// and Mistral model/pricing references. It added GPT-6 Astra, Claude Fable/Mythos 5.1,
// Gemini 3.8/3.7 Flash, and Grok 4.6, and recorded Anthropic's permanent Sonnet 5 rate.
//
// The 2026-12-15 refresh (docs/model-catalog/2026-12-15-catalog-refresh.md) re-read every
// official page above plus the Anthropic/OpenAI deprecation pages. It added Claude Opus,
// Sonnet and Haiku 5.5 (now the Anthropic route targets), Fable/Mythos 5.2, the GPT-6.x
// line, Gemini 4, Grok 4.7 and Mistral Large 4, and restored gpt-5.6-sol to OpenAI's
// published $5/$30 (an unsourced $4/$20 edit had replaced it). DeepSeek now prices by
// time of day, which this schema cannot express; its rows are unchanged and flagged.
// Future reviewed changes can arrive through the runtime catalog channel; this array is
// the package's last-good floor, not a claim that a shipped package stays current forever.
//
// The 4 rows that could NOT be re-confirmed are claude-3-opus, claude-3-7-sonnet,
// claude-3-5-sonnet and claude-3-haiku: fully retired, and no longer carried on
// Anthropic's pricing page at all. They are KEPT deliberately — peek prices historical
// calls at the rates in force on the day they happened, so deleting them would make an
// old transcript unpriceable rather than correctly priced. They cannot go stale in the
// forward direction, because a retired model gets no new traffic.
//
// Shape of an entry:
//   in, out            $/Mtok for fresh input and output. Required.
//   cacheRead          $/Mtok for a prompt-cache hit. Absent => provider has no
//                      cache-read discount for this model; fresh `in` is used.
//   cacheWrite         $/Mtok to WRITE the cache. Absent => the provider does not
//                      charge separately for cache writes (OpenAI pre-5.6, Google,
//                      xAI, DeepSeek): writes bill at `in`.
//   cacheWrite1h       $/Mtok for a 1-hour-TTL cache write, where the provider sells
//                      one (Anthropic only). Claude Code writes 1h entries, so this
//                      is the rate that actually applies to most Claude Code sessions.
//   longContext        { over, in, out, cacheRead } — a second price tier that kicks
//                      in once the request's input exceeds `over` tokens.
//   window             { from, until, in, out, ... } — a promotional/intro price that
//                      applies only inside a date range.
//   speed              { fast: {in, out} } — premium-latency pricing.
//
// Open-weight families (Llama, Qwen, and self-hosted Mistral) are deliberately absent.
// They have no single list price — the same weights cost 3-12x more on one host than
// another — so pricing them against any one host would invent a number. They resolve
// to null (unpriceable) unless the user configures a host; see resolveModel().

const BUNDLED_CATALOG_AS_OF = '2026-12-24';

// Anthropic bills prompt-cache traffic as a multiple of the model's input rate:
// reads at 0.1x, 5-minute writes at 1.25x, 1-hour writes at 2x. Expressed as
// multipliers rather than per-model dollars because they hold across the family.
const ANTHROPIC_CACHE = { read: 0.1, write5m: 1.25, write1h: 2.0 };

function anthropic(id, tier, inRate, outRate, extra) {
  return Object.assign({
    id, family: 'anthropic', tier, in: inRate, out: outRate,
    cacheRead: inRate * ANTHROPIC_CACHE.read,
    cacheWrite: inRate * ANTHROPIC_CACHE.write5m,
    cacheWrite1h: inRate * ANTHROPIC_CACHE.write1h,
  }, extra || {});
}

// Ordered longest-prefix-first within each family; resolveModel() picks the most
// specific match so `claude-opus-4-8` never falls through to a `claude-opus` rule.
// `tier` is a CAPABILITY class (haiku|sonnet|opus), declared here so it is reviewed
// alongside the price rather than guessed from the model's name at runtime.
//
// It is NEVER a price proxy. Savings compare catalog dollars directly (see tagline.js),
// because capability rank and price rank genuinely disagree: `claude-fable-5` is a top
// model at $60/Mtok blended while `claude-opus-5` is a top model at $30, and Mistral's
// flagship costs less than its mid model. The old name-regex tier conflated the two and
// silently mis-classified 22 of 75 entries by falling through to 'sonnet'.
const BUNDLED_CATALOG = [
  // ---- Anthropic ------------------------------------------------------------
  // A new provider id becomes priceable before it becomes routable. The newest
  // generation is deliberately quarantined until a reviewed catalog change confirms
  // its capability/behavior; provider availability alone is only an entitlement check.
  // Fable/Mythos are top-class models priced ABOVE Opus 5 ($60 vs $30 blended). Tier
  // says "as capable as Opus"; it deliberately says nothing about which is cheaper.
  // 5.2 generation: Anthropic's page gives cache hits at 0.025x input ($0.20), not the
  // family's usual 0.1x, so cacheRead is stated explicitly. Fable/Mythos stay quarantined
  // as top-class targets; Opus 5.5 is the provider's recommended default for most work.
  anthropic('claude-fable-5-2', 'opus', 8, 40,
    { cacheRead: 0.2, routingEligible: false, speed: { fast: { in: 16, out: 80 } } }),
  // Limited availability (verified organizations only), so never an automatic target.
  anthropic('claude-mythos-5-2', 'opus', 8, 40,
    { cacheRead: 0.2, routingEligible: false, speed: { fast: { in: 16, out: 80 } } }),
  anthropic('claude-fable-5-1', 'opus', 10, 50,
    { cacheRead: 0.25, routingEligible: false }),
  anthropic('claude-mythos-5-1', 'opus', 10, 50,
    { cacheRead: 0.25, routingEligible: false }),
  anthropic('claude-fable-5', 'opus', 10, 50),
  anthropic('claude-mythos-5', 'opus', 10, 50),
  // Canonical id is `claude-mythos`: normalizeId() strips a `-preview` suffix, so an
  // entry literally named `claude-mythos-preview` could never be matched.
  anthropic('claude-mythos', 'opus', 10, 50, { aliases: ['claude-mythos-preview'] }),
  // Claude 5.6 (read 2026-12-23). Source for ids:
  // https://platform.claude.com/docs/en/about-claude/models/overview ; for every rate
  // (input, output, 0.05x cache hits, 5m/1h cache writes, fast mode):
  // https://platform.claude.com/docs/en/about-claude/pricing . Priceable, NOT route
  // targets: making one a target is the decide-path owner's choice.
  anthropic('claude-opus-5-6', 'opus', 4, 20,
    { cacheRead: 0.2, routingEligible: false, speed: { fast: { in: 8, out: 40 } } }),
  anthropic('claude-sonnet-5-6', 'sonnet', 2, 10, { cacheRead: 0.1, routingEligible: false }),
  // Opus 5.5 and Sonnet 5.5: cache hits are 0.05x input per Anthropic's footnote.
  // Like every Claude 4.6+ model they bill the full 1M window at the standard rate.
  anthropic('claude-opus-5-5', 'opus', 4, 20,
    { cacheRead: 0.2, speed: { fast: { in: 8, out: 40 } } }),
  // Opus 5 / 4.8 / 4.7 / 4.6 / 4.5 are all $5/$25 — a 3x drop from the Opus 4.1
  // era. Fast mode is a genuinely different SKU on Opus 5 and 4.8.
  anthropic('claude-opus-5', 'opus', 5, 25, { speed: { fast: { in: 10, out: 50 } } }),
  anthropic('claude-opus-4-8', 'opus', 5, 25, { speed: { fast: { in: 10, out: 50 } } }),
  anthropic('claude-opus-4-7', 'opus', 5, 25),
  anthropic('claude-opus-4-6', 'opus', 5, 25),
  anthropic('claude-opus-4-5', 'opus', 5, 25),
  anthropic('claude-opus-4-1', 'opus', 15, 75, { routingEligible: false }),
  anthropic('claude-opus-4', 'opus', 15, 75, { routingEligible: false }),
  anthropic('claude-3-opus', 'opus', 15, 75, { routingEligible: false }),
  anthropic('claude-sonnet-5-5', 'sonnet', 2, 10, { cacheRead: 0.1 }),
  // Anthropic made the $2/$10 Sonnet 5 launch rate permanent.
  anthropic('claude-sonnet-5', 'sonnet', 2, 10),
  anthropic('claude-sonnet-4-6', 'sonnet', 3, 15),
  anthropic('claude-sonnet-4-5', 'sonnet', 3, 15, { routingEligible: false }),
  anthropic('claude-sonnet-4', 'sonnet', 3, 15, { routingEligible: false }),
  anthropic('claude-3-7-sonnet', 'sonnet', 3, 15, { routingEligible: false }),
  anthropic('claude-3-5-sonnet', 'sonnet', 3, 15, { routingEligible: false }),
  // Haiku 5.5 is the one tiered Claude model: prompts over 100,000 tokens (counting
  // cache reads and writes, which inputTotal()/total_in already do) bill at 5x.
  anthropic('claude-haiku-5-5', 'haiku', 0.1, 0.5,
    { longContext: { over: 100000, in: 0.5, out: 2.5, cacheRead: 0.05 } }),
  anthropic('claude-haiku-4-5', 'haiku', 1, 5),
  anthropic('claude-3-5-haiku', 'haiku', 0.8, 4, { routingEligible: false }),
  anthropic('claude-3-haiku', 'haiku', 0.25, 1.25, { routingEligible: false }),

  // ---- OpenAI ---------------------------------------------------------------
  // Cached input is an explicit published rate per model (not a uniform multiplier).
  // Only the 5.6 family charges for cache WRITES; everything older writes free.
  //
  // LONG CONTEXT, ADDED 2026-08-09. OpenAI publishes a second price tier above 272k
  // INPUT tokens for six models, and this catalog had none of them: every one of those
  // rows priced a >272k call at the short rate, understating input by 2x and output by
  // 1.5x. That is the plain "wrong rate here is a wrong number in front of the user"
  // failure this file's header names — it moved `actualCost` (reported as spend), not
  // just a counterfactual.
  //
  // The higher rate applies to the WHOLE request once the threshold is crossed, not to
  // the excess tokens, which is exactly what ratesFor() already does for Google and xAI
  // ("this replaces the rates rather than blending").
  //
  // No `cacheWrite` is listed on the long rows on purpose: ratesFor() rescales it inside
  // the model's OWN sheet (lc.in * cacheWrite/in), and that derivation reproduces
  // OpenAI's published long-context cache-write rates EXACTLY — $12.50 / $5.00 / $0.50
  // for sol / terra / luna. Restating them here would be a second copy that can drift.
  //
  // gpt-5.5-pro's long tier was added 2026-12-24, when OpenAI's pricing page showed one.
  // GPT-6 is catalogued for honest accounting and exact operator pins, but not yet an
  // automatic target. This prevents a newly marketed tier from silently lowering
  // real-world task quality before its behavior is reviewed.
  // GPT-6.x (2026-12-15): astra=top, sol=top, terra=mid, luna=cheap, matching how the
  // 5.6 line is tiered. All quarantined pending review, like gpt-6-astra before them.
  // cacheWrite is OpenAI's 30-minute write; the 12-hour write has no field here.
  { id: 'gpt-6.3-astra', family: 'openai', tier: 'opus', in: 8, out: 40,
    cacheRead: 0.4, cacheWrite: 10, routingEligible: false,
    longContext: { over: 272000, in: 16, out: 60, cacheRead: 0.8 } },
  { id: 'gpt-6.2-astra', family: 'openai', tier: 'opus', in: 8, out: 40,
    cacheRead: 0.4, cacheWrite: 10, routingEligible: false,
    longContext: { over: 272000, in: 16, out: 60, cacheRead: 0.8 } },
  { id: 'gpt-6.2-sol', family: 'openai', tier: 'opus', in: 2, out: 10,
    cacheRead: 0.1, cacheWrite: 2.5, routingEligible: false,
    longContext: { over: 272000, in: 4, out: 15, cacheRead: 0.2 } },
  { id: 'gpt-6.1-sol', family: 'openai', tier: 'opus', in: 2, out: 10,
    cacheRead: 0.1, cacheWrite: 2.5, routingEligible: false,
    longContext: { over: 272000, in: 4, out: 15, cacheRead: 0.2 } },
  { id: 'gpt-6-sol', family: 'openai', tier: 'opus', in: 2, out: 10,
    cacheRead: 0.2, cacheWrite: 2.5, routingEligible: false,
    longContext: { over: 272000, in: 4, out: 15, cacheRead: 0.4 } },
  { id: 'gpt-6.1-terra', family: 'openai', tier: 'sonnet', in: 1, out: 5,
    cacheRead: 0.05, cacheWrite: 1.25, routingEligible: false,
    longContext: { over: 272000, in: 2, out: 7.5, cacheRead: 0.1 } },
  { id: 'gpt-6-luna', family: 'openai', tier: 'haiku', in: 0.1, out: 0.5,
    cacheRead: 0.01, cacheWrite: 0.125, routingEligible: false,
    longContext: { over: 272000, in: 0.2, out: 0.75, cacheRead: 0.02 } },
  { id: 'gpt-6-astra', family: 'openai', tier: 'opus', in: 10, out: 50,
    cacheRead: 1, cacheWrite: 12.5, routingEligible: false,
    longContext: { over: 272000, in: 20, out: 75, cacheRead: 2 } },
  // Restored 2026-12-15 to OpenAI's published sheet (read twice that day). The row had
  // been $4/$20/$0.40/$5 since db7be20 with no cited source; $5/$30/$0.50/$6.25 is what
  // it carried from 207af25 on and what the page still shows, with no change notice.
  { id: 'gpt-5.6-sol', family: 'openai', tier: 'opus', in: 5, out: 30, cacheRead: 0.5, cacheWrite: 6.25,
    aliases: ['gpt-5.6'], longContext: { over: 272000, in: 10, out: 45, cacheRead: 1 } },
  { id: 'gpt-5.6-terra', family: 'openai', tier: 'sonnet', in: 2, out: 12, cacheRead: 0.2, cacheWrite: 2.5,
    longContext: { over: 272000, in: 4, out: 18, cacheRead: 0.4 } },
  { id: 'gpt-5.6-luna', family: 'openai', tier: 'haiku', in: 0.2, out: 1.2, cacheRead: 0.02, cacheWrite: 0.25,
    longContext: { over: 272000, in: 0.4, out: 1.8, cacheRead: 0.04 } },
  { id: 'gpt-5.5-pro', family: 'openai', tier: 'opus', in: 30, out: 180,
    longContext: { over: 272000, in: 60, out: 270 } },
  { id: 'gpt-5.5', family: 'openai', tier: 'opus', in: 5, out: 30, cacheRead: 0.5,
    longContext: { over: 272000, in: 10, out: 45, cacheRead: 1 } },
  { id: 'gpt-5.4-mini', family: 'openai', tier: 'haiku', in: 0.75, out: 4.5, cacheRead: 0.075 },
  { id: 'gpt-5.4-nano', family: 'openai', tier: 'haiku', in: 0.2, out: 1.25, cacheRead: 0.02 },
  // No cacheRead published for the -pro SKUs, so cache traffic bills at input — and the
  // long tier inherits that: it names no cacheRead either, so ratesFor falls back to $60.
  { id: 'gpt-5.4-pro', family: 'openai', tier: 'opus', in: 30, out: 180,
    longContext: { over: 272000, in: 60, out: 270 } },
  { id: 'gpt-5.4', family: 'openai', tier: 'sonnet', in: 2.5, out: 15, cacheRead: 0.25,
    longContext: { over: 272000, in: 5, out: 22.5, cacheRead: 0.5 } },
  { id: 'gpt-5.2-pro', family: 'openai', tier: 'opus', in: 21, out: 168 },
  { id: 'gpt-5.2', family: 'openai', tier: 'sonnet', in: 1.75, out: 14, cacheRead: 0.175 },
  { id: 'gpt-5.1', family: 'openai', tier: 'sonnet', in: 1.25, out: 10, cacheRead: 0.125 },
  { id: 'gpt-5-mini', routingEligible: false, family: 'openai', tier: 'haiku', in: 0.25, out: 2, cacheRead: 0.025 },
  { id: 'gpt-5-nano', routingEligible: false, family: 'openai', tier: 'haiku', in: 0.05, out: 0.4, cacheRead: 0.005 },
  { id: 'gpt-5-pro', routingEligible: false, family: 'openai', tier: 'opus', in: 15, out: 120 },
  { id: 'gpt-5', routingEligible: false, family: 'openai', tier: 'sonnet', in: 1.25, out: 10, cacheRead: 0.125 },
  { id: 'gpt-4.1-mini', family: 'openai', tier: 'haiku', in: 0.4, out: 1.6, cacheRead: 0.1 },
  { id: 'gpt-4.1-nano', routingEligible: false, family: 'openai', tier: 'haiku', in: 0.1, out: 0.4, cacheRead: 0.025 },
  { id: 'gpt-4.1', family: 'openai', tier: 'sonnet', in: 2, out: 8, cacheRead: 0.5 },
  { id: 'gpt-4o-mini', family: 'openai', tier: 'haiku', in: 0.15, out: 0.6, cacheRead: 0.075 },
  { id: 'gpt-4o', family: 'openai', tier: 'sonnet', in: 2.5, out: 10, cacheRead: 1.25 },
  { id: 'o1-pro', routingEligible: false, family: 'openai', tier: 'opus', in: 150, out: 600 },
  { id: 'o1', routingEligible: false, family: 'openai', tier: 'opus', in: 15, out: 60, cacheRead: 7.5 },
  { id: 'o3-pro', routingEligible: false, family: 'openai', tier: 'opus', in: 20, out: 80 },
  { id: 'o3-mini', routingEligible: false, family: 'openai', tier: 'haiku', in: 1.1, out: 4.4, cacheRead: 0.55 },
  { id: 'o3', routingEligible: false, family: 'openai', tier: 'sonnet', in: 2, out: 8, cacheRead: 0.5 },
  { id: 'o4-mini', routingEligible: false, family: 'openai', tier: 'haiku', in: 1.1, out: 4.4, cacheRead: 0.275 },
  // Added 2026-12-24 from OpenAI's pricing page (Specialized models and Codex tables). All
  // need approval or are special configurations, so none is an automatic target.
  { id: 'gpt-6.2-cyber', family: 'openai', tier: 'opus', in: 40, out: 200,
    cacheRead: 2, cacheWrite: 50, routingEligible: false,
    longContext: { over: 272000, in: 80, out: 300, cacheRead: 4 } },
  { id: 'gpt-6-cyber', family: 'openai', tier: 'opus', in: 20, out: 100,
    cacheRead: 2, cacheWrite: 25, routingEligible: false,
    longContext: { over: 272000, in: 40, out: 150, cacheRead: 4 } },
  { id: 'gpt-5.6-cyber', family: 'openai', tier: 'opus', in: 12.5, out: 75,
    cacheRead: 1.25, cacheWrite: 15.625, routingEligible: false },
  { id: 'gpt-5.5-cyber-preview', family: 'openai', tier: 'opus', in: 12.5, out: 75,
    cacheRead: 1.25, routingEligible: false },
  { id: 'gpt-6-rosalind', family: 'openai', tier: 'opus', in: 10, out: 50,
    cacheRead: 1, cacheWrite: 12.5, routingEligible: false,
    longContext: { over: 272000, in: 20, out: 75, cacheRead: 2 } },
  { id: 'gpt-rosalind-research', family: 'openai', tier: 'opus', in: 5, out: 25,
    cacheRead: 0.5, routingEligible: false },
  { id: 'gpt-rosalind-discovery', family: 'openai', tier: 'opus', in: 5, out: 25,
    cacheRead: 0.5, routingEligible: false },
  { id: 'gpt-6.3-astra-law', family: 'openai', tier: 'opus', in: 8, out: 40,
    cacheRead: 0.4, cacheWrite: 10, routingEligible: false,
    longContext: { over: 272000, in: 16, out: 60, cacheRead: 0.8 } },
  { id: 'gpt-6.2-astra-law', family: 'openai', tier: 'opus', in: 8, out: 40,
    cacheRead: 0.4, cacheWrite: 10, routingEligible: false,
    longContext: { over: 272000, in: 16, out: 60, cacheRead: 0.8 } },
  { id: 'gpt-6-astra-law', family: 'openai', tier: 'opus', in: 10, out: 50,
    cacheRead: 1, routingEligible: false,
    longContext: { over: 272000, in: 20, out: 75, cacheRead: 2 } },
  { id: 'gpt-6.3-astra-healthcare', family: 'openai', tier: 'opus', in: 8, out: 40,
    cacheRead: 0.4, cacheWrite: 10, routingEligible: false,
    longContext: { over: 272000, in: 16, out: 60, cacheRead: 0.8 } },
  { id: 'gpt-6.2-astra-healthcare', family: 'openai', tier: 'opus', in: 8, out: 40,
    cacheRead: 0.4, cacheWrite: 10, routingEligible: false,
    longContext: { over: 272000, in: 16, out: 60, cacheRead: 0.8 } },
  { id: 'gpt-6.2-sol-healthcare', family: 'openai', tier: 'opus', in: 2, out: 10,
    cacheRead: 0.1, cacheWrite: 2.5, routingEligible: false,
    longContext: { over: 272000, in: 4, out: 15, cacheRead: 0.2 } },
  { id: 'gpt-6-astra-healthcare', family: 'openai', tier: 'opus', in: 10, out: 50,
    cacheRead: 1, routingEligible: false,
    longContext: { over: 272000, in: 20, out: 75, cacheRead: 2 } },
  { id: 'gpt-6.1-sol-healthcare', family: 'openai', tier: 'opus', in: 2, out: 10,
    cacheRead: 0.1, routingEligible: false,
    longContext: { over: 272000, in: 4, out: 15, cacheRead: 0.2 } },
  { id: 'gpt-6.1-terra-healthcare', family: 'openai', tier: 'sonnet', in: 1, out: 5,
    cacheRead: 0.05, cacheWrite: 1.25, routingEligible: false,
    longContext: { over: 272000, in: 2, out: 7.5, cacheRead: 0.1 } },
  { id: 'gpt-6-luna-healthcare', family: 'openai', tier: 'haiku', in: 0.1, out: 0.5,
    cacheRead: 0.01, cacheWrite: 0.125, routingEligible: false,
    longContext: { over: 272000, in: 0.2, out: 0.75, cacheRead: 0.02 } },
  { id: 'gpt-5.3-codex', family: 'openai', tier: 'sonnet', in: 1.75, out: 14,
    cacheRead: 0.175, routingEligible: false },

  // ---- Google ---------------------------------------------------------------
  // Gemini Pro tiers price by prompt size; cached-content storage is billed per
  // hour and is NOT attributable to a single call, so it is deliberately omitted.
  // 3.8/3.7 are likewise priceable-but-quarantined; 3.6 remains the reviewed default.
  // Gemini 4 (carbon / neon / hydrogen) and helium are catalogued ONCE, in the Antigravity
  // block below (owner's 2026-12-20 spec, tiers pinned by test_router_gemini_parity.py).
  // The 2026-12-15 refresh read different tiers (neon sonnet, hydrogen haiku) and cache
  // rates off Google's page; that disagreement is open, see
  // docs/model-catalog/2026-12-15-catalog-refresh.md. Do not add a second entry here:
  // a duplicate id was priced twice and inflated the same-tier pins.
  { id: 'gemini-3.8-flash', family: 'google', tier: 'sonnet', in: 1.5, out: 7.5, cacheRead: 0.15,
    routingEligible: false,
    window: { from: '2026-09-01', until: '2026-12-31', in: 0.75, out: 3.75, cacheRead: 0.075 } },
  { id: 'gemini-3.7-flash', family: 'google', tier: 'sonnet', in: 1.5, out: 7.5,
    cacheRead: 0.15, routingEligible: false },
  { id: 'gemini-3.6-flash', family: 'google', tier: 'sonnet', in: 1.5, out: 7.5, cacheRead: 0.15,
    window: { from: '2026-12-15', until: '2026-12-31', in: 0.75, out: 3.75, cacheRead: 0.075 } },
  // Added 2026-12-24 from Google's pricing page (text/image/video rates; audio costs more).
  { id: 'gemini-3-flash', family: 'google', tier: 'sonnet', in: 0.5, out: 3, cacheRead: 0.05,
    routingEligible: false, aliases: ['gemini-3-flash-preview'] },
  { id: 'gemini-3.5-flash-lite', family: 'google', tier: 'haiku', in: 0.3, out: 2.5, cacheRead: 0.03 },
  { id: 'gemini-3.5-flash', family: 'google', tier: 'sonnet', in: 1.5, out: 9, cacheRead: 0.15 },
  { id: 'gemini-3.1-flash-lite', family: 'google', tier: 'haiku', in: 0.25, out: 1.5, cacheRead: 0.025 },
  { id: 'gemini-3.1-pro', family: 'google', tier: 'opus', in: 2, out: 12, cacheRead: 0.2,
    longContext: { over: 200000, in: 4, out: 18, cacheRead: 0.4 } },
  { id: 'gemini-2.5-pro', family: 'google', tier: 'opus', in: 1.25, out: 10, cacheRead: 0.125,
    longContext: { over: 200000, in: 2.5, out: 15, cacheRead: 0.25 } },
  // ---- Gemini 4 / Helium (Antigravity lineup) -----------------------------------------
  // Rates and tiers are from the owner's "Cheaper Router v2 -- Gemini / Antigravity" spec,
  // 2026-12-20. NOT read from Google's documentation (they post-date the author's training
  // data), so treat every figure here as the owner's word. The spec gives NO prompt-cache
  // rates; those were added from Google's page on 2026-12-24 (below).
  // QUARANTINED (routingEligible: false): the tier cascade must never route a caller TO
  // these; they are catalogued so a request that NAMES one is priced and tier-capped, and
  // so fingerprints_gemini.py reads its prices here instead of keeping a second table.
  // Carbon's window is its pre-2026-12-01 price (API doubled $2/$10 -> $4/$20 that day).
  // Cached reads: added 2026-12-24 from Google's pricing page ("Context caching price"), which the
  // owner settled on (spec 006 D4: official prices only). Each row's window names its old input
  // price for cached reads, so that calls before the change price as before.
  // `gemini-4-argon` was retired 2026-11-30 and is served by Carbon, hence the alias.
  // The Antigravity 3x quota weight on Carbon is NOT a price and lives in the fingerprint.
  { id: 'gemini-4-carbon', family: 'google', tier: 'opus', in: 4, out: 20,
    routingEligible: false, aliases: ['gemini-4-argon'], cacheRead: 0.2,
    window: { until: '2026-11-30', in: 2, out: 10, cacheRead: 2 } },
  { id: 'gemini-4-neon', family: 'google', tier: 'opus', in: 3, out: 15, routingEligible: false,
    cacheRead: 0.15,
    window: { until: '2026-12-23', in: 3, out: 15, cacheRead: 3 } },
  { id: 'gemini-helium', family: 'google', tier: 'sonnet', in: 1.5, out: 7.5, routingEligible: false,
    cacheRead: 0.075,
    window: { until: '2026-12-23', in: 1.5, out: 7.5, cacheRead: 1.5 } },
  { id: 'gemini-4-hydrogen', family: 'google', tier: 'sonnet', in: 1.5, out: 7.5,
    routingEligible: false, cacheRead: 0.075,
    window: { until: '2026-12-23', in: 1.5, out: 7.5, cacheRead: 1.5 } },
  { id: 'gemini-2.5-flash-lite', family: 'google', tier: 'haiku', in: 0.1, out: 0.4, cacheRead: 0.01 },
  { id: 'gemini-2.5-flash', family: 'google', tier: 'sonnet', in: 0.3, out: 2.5, cacheRead: 0.03 },

  // ---- xAI ------------------------------------------------------------------
  // Every current Grok model doubles its rate above a 200k-token prompt.
  // Grok 4.6 remains quarantined while the reviewed 4.5 target stays active.
  { id: 'grok-4.7', family: 'xai', tier: 'opus', in: 2, out: 6, cacheRead: 0.5,
    routingEligible: false,
    longContext: { over: 200000, in: 4, out: 12, cacheRead: 1 } },
  { id: 'grok-4.6', family: 'xai', tier: 'opus', in: 2, out: 6, cacheRead: 0.5,
    routingEligible: false,
    longContext: { over: 200000, in: 4, out: 12, cacheRead: 1 } },
  { id: 'grok-4.5', family: 'xai', tier: 'opus', in: 2, out: 6, cacheRead: 0.3,
    longContext: { over: 200000, in: 4, out: 12, cacheRead: 0.6 } },
  { id: 'grok-4.3', family: 'xai', tier: 'sonnet', in: 1.25, out: 2.5, cacheRead: 0.2,
    longContext: { over: 200000, in: 2.5, out: 5, cacheRead: 0.4 } },
  { id: 'grok-4.20', aliases: ['grok-4.20-multi-agent-0309', 'grok-4.20-0309-reasoning', 'grok-4.20-0309-non-reasoning'], family: 'xai', tier: 'sonnet', in: 1.25, out: 2.5, cacheRead: 0.2,
    longContext: { over: 200000, in: 2.5, out: 5, cacheRead: 0.4 } },
  { id: 'grok-build-0.1', family: 'xai', tier: 'haiku', in: 1, out: 2, cacheRead: 0.2,
    longContext: { over: 200000, in: 2, out: 4, cacheRead: 0.4 } },
  // Composer 2.5 -- Grok Build's own agentic model (the former Cursor Composer). Rates read
  // 2026-12-20 from docs.grok.com/build/agents-window/models/cursor-composer-2-5: $0.5 in /
  // $0.2 cached / $2.5 out, 200k context, no long-context tier listed. The Fast variant is
  // $3 / $0.5 / $15 -- 6x, NOT a doubling -- and the page gives it no model id of its own
  // ("Composer 2.5 (Fast)"), so `speed.fast` prices it only for a caller that flags fast.
  // QUARANTINED (routingEligible: false): the page documents it only as an in-product model
  // and never mentions an HTTP API, so nothing here may route a caller TO it. It is
  // catalogued so a request that NAMES it is priced and tier-capped (an unpriceable model
  // gets no dollar ceiling) and so detectFamily() puts it in the xai vendor guard.
  { id: 'composer-2.5', family: 'xai', tier: 'haiku', in: 0.5, out: 2.5, cacheRead: 0.2,
    routingEligible: false,
    speed: { fast: { in: 3, out: 15, cacheRead: 0.5 } } },

  // ---- DeepSeek -------------------------------------------------------------
  // Read 2026-12-24 from https://api-docs.deepseek.com/quick_start/pricing . The page prices by
  // the hour; a row holds the PEAK price (01:00-04:00 and 06:00-10:00 UTC on Chinese working
  // days), so a call at any other hour, which costs half, is shown at twice its price until
  // schema 2 can hold `offPeak`. A window up to the day before the page was read keeps the earlier
  // price for earlier calls. `deepseek-v4-flash` is a retired name billed as `deepseek-flash`.
  { id: 'deepseek-flash', family: 'deepseek', tier: 'haiku', in: 0.3, out: 1.2, cacheRead: 0.006,
    routingEligible: false },
  { id: 'deepseek-v4-flash', family: 'deepseek', tier: 'haiku', in: 0.3, out: 1.2, cacheRead: 0.006,
    window: { until: '2026-12-23', in: 0.14, out: 0.28, cacheRead: 0.0028 } },
  { id: 'deepseek-v4-pro', family: 'deepseek', tier: 'opus', in: 1.32, out: 3.96, cacheRead: 0.044,
    window: { until: '2026-12-23', in: 0.435, out: 0.87, cacheRead: 0.003625 } },

  // ---- Microsoft MAI (GitHub Copilot per-token rates) -----------------------
  // Source: GitHub's Copilot models-and-pricing table (github/docs
  // data/tables/copilot/models-and-pricing.yml and its footnotes), read 2026-12-15.
  // Both models sit at a promotional rate "until May 17, 2027"; "Starting May 17, 2027"
  // the rates below apply. The window has no published start, and neither id has any
  // history before its launch, so an open `from` reprices nothing that predates it.
  // Copilot is the only seller GitHub's page names; no first-party Microsoft API price
  // was found. Quarantined: priced for reporting, never a route target.
  { id: 'mai-code-2', family: 'microsoft', tier: 'opus', in: 1, out: 5, cacheRead: 0.05,
    routingEligible: false,
    window: { until: '2027-05-16', in: 0.5, out: 2.5, cacheRead: 0.025 } },
  { id: 'mai-code-2-flash', family: 'microsoft', tier: 'haiku', in: 0.1, out: 0.5, cacheRead: 0.01,
    routingEligible: false,
    window: { until: '2027-05-16', in: 0.05, out: 0.25, cacheRead: 0.005 } },

  // ---- Mistral (hosted la Plateforme rates) ---------------------------------
  { id: 'mistral-medium-3.5', family: 'mistral', tier: 'sonnet', in: 1.5, out: 7.5 },
  { id: 'mistral-small-4', aliases: ['mistral-small-2603'], family: 'mistral', tier: 'haiku', in: 0.15, out: 0.6 },
  // Large 4 is GA and is Mistral's named replacement for the deprecated Large 3 and
  // Medium 3.5. The floating `mistral-large` API alias is deliberately not mapped: it
  // will move. ROUTING-APPROVED 2026-12-20 by the owner (it had been quarantined pending
  // exactly this review) and the opus-tier route target below.
  { id: 'mistral-large-4', family: 'mistral', tier: 'opus', in: 0.7, out: 2.1, cacheRead: 0.07,
    aliases: ['mistral-large-4-0'] },
  // Mistral 5 Nano / Flash -- Public Preview since 2026-12-17. Rates read 2026-12-20 from
  // docs.mistral.ai/inference/pricing and the 2026-12-17 release note: Nano $0.105 in /
  // $0.0125 cached / $0.30 out, Flash $0.21 / $0.025 / $0.60; both 1M context, no
  // long-context tier or window listed. Tiers are the owner's 2026-12-20 decision (Nano
  // haiku, Flash sonnet, Large 4 opus), taken on price order and on Large 4 being the GA
  // model that floors correctness-critical requests -- NOT on Mistral's own claim that
  // Nano or Flash outperforms Large 4, which is the vendor's eval and is not used here.
  // Preview models can change under a stable id; re-read the pages when bumping.
  { id: 'mistral-5-nano', family: 'mistral', tier: 'haiku', in: 0.105, out: 0.3,
    cacheRead: 0.0125, aliases: ['mistral-5-0-nano'] },
  { id: 'mistral-5-flash', family: 'mistral', tier: 'sonnet', in: 0.21, out: 0.6,
    cacheRead: 0.025, aliases: ['mistral-5-0-flash'] },
  { id: 'mistral-large-3', aliases: ['mistral-large-2512'], family: 'mistral', tier: 'opus', in: 0.5, out: 1.5 },
  { id: 'magistral-medium', aliases: ['magistral-medium-2509'], routingEligible: false, family: 'mistral', tier: 'sonnet', in: 2, out: 5 },
  { id: 'magistral-small', aliases: ['magistral-small-2509'], routingEligible: false, family: 'mistral', tier: 'haiku', in: 0.5, out: 1.5 },
  { id: 'devstral-small-2', aliases: ['labs-devstral-small-2512'], routingEligible: false, family: 'mistral', tier: 'haiku', in: 0.1, out: 0.3 },
  { id: 'devstral-2', aliases: ['devstral-2512'], routingEligible: false, family: 'mistral', tier: 'sonnet', in: 0.4, out: 2 },
  { id: 'codestral', aliases: ['codestral-2508'], family: 'mistral', tier: 'sonnet', in: 0.3, out: 0.9 },
  { id: 'ministral-3-14b', aliases: ['ministral-14b-2512'], family: 'mistral', tier: 'haiku', in: 0.2, out: 0.2 },
  { id: 'ministral-3-8b', aliases: ['ministral-8b-2512'], family: 'mistral', tier: 'haiku', in: 0.15, out: 0.15 },
  { id: 'ministral-3-3b', aliases: ['ministral-3b-2512'], family: 'mistral', tier: 'haiku', in: 0.1, out: 0.1 },
  { id: 'mistral-nemo', aliases: ['open-mistral-nemo-2407', 'open-mistral-nemo'], routingEligible: false, family: 'mistral', tier: 'haiku', in: 0.15, out: 0.15 },
  { id: 'mixtral-8x22b', aliases: ['open-mixtral-8x22b'], routingEligible: false, family: 'mistral', tier: 'sonnet', in: 2, out: 6 },
  { id: 'mixtral-8x7b', aliases: ['open-mixtral-8x7b'], routingEligible: false, family: 'mistral', tier: 'haiku', in: 0.7, out: 0.7 },

  // ---- Moonshot / Kimi K3 series (api.moonshot.ai list rates) ---------------
  // Added 2026-12-20. List rates: $2 / $10 (cached $0.20) for K3.1 Pro and $3 / $15 (cached
  // $0.30) for K3, 1,048,576-token context for both. What was READ: the vendor page
  // platform.kimi.ai/docs/pricing/chat-k3 states the context window, the model ids and the
  // K2 retirement notice, but its price tables came back EMPTY in the fetched text, so the
  // dollar figures rest on third-party aggregators that cite it plus the owner's brief --
  // re-read them from the live page before the next CATALOG_AS_OF bump. Not read anywhere:
  // any long-context surcharge (none reported).
  // `tier` is the PRICE / ceiling class (K3 costs 1.5x K3.1 Pro), NOT coding quality: K3
  // scores 23.03% on Terminal-Bench 4.1 in Claude Code against 59.70% for K3.1 Pro.
  // QUARANTINED (routingEligible: false), like composer-2.5: the route-target contract needs
  // a haiku-class model per family (a slot may only fall back to a LOWER tier) and Moonshot
  // publishes no small model, so nothing here may route a caller TO Kimi. They are catalogued
  // so a request that NAMES one is priced and tier-capped, and so detectFamily() puts it in
  // the cross-vendor guard instead of letting it be answered by another vendor's model.
  // The K2 series is deliberately NOT priced here: closed to new accounts 2026-10-31,
  // retirement planned by end of December 2026, and fingerprints_kimi.py hard-blocks it.
  { id: 'kimi-k3.1-pro', family: 'moonshot', tier: 'sonnet', in: 2, out: 10, cacheRead: 0.2,
    routingEligible: false },
  { id: 'kimi-k3', family: 'moonshot', tier: 'opus', in: 3, out: 15, cacheRead: 0.3,
    routingEligible: false },
].map((entry) => Object.assign({ routingEligible: true }, entry));

const CATALOG_MAX_BYTES = 2 * 1024 * 1024;
const MODEL_ID_RE = /^[a-z0-9][a-z0-9._:@/-]{0,127}$/;
const FAMILY_RE = /^[a-z0-9_-]{1,32}$/;
const ISO_DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
const TIERS = ['haiku', 'sonnet', 'opus'];

function validDay(value) {
  if (!ISO_DAY_RE.test(String(value || ''))) return false;
  try { return new Date(String(value) + 'T00:00:00Z').toISOString().slice(0, 10) === value; }
  catch { return false; }
}

function validateRateSheet(sheet, label, errors, requireBase) {
  if (!sheet || typeof sheet !== 'object' || Array.isArray(sheet)) {
    errors.push(label + ' must be an object');
    return;
  }
  const required = requireBase ? ['in', 'out'] : [];
  for (const key of required) {
    if (!Number.isFinite(sheet[key]) || sheet[key] <= 0) errors.push(label + '.' + key + ' is required and positive');
  }
  for (const key of ['in', 'out', 'cacheRead', 'cacheWrite', 'cacheWrite1h']) {
    if (sheet[key] != null && (!Number.isFinite(sheet[key]) || sheet[key] < 0 || sheet[key] > 1000)) {
      errors.push(label + '.' + key + ' is outside 0-1000');
    }
  }
}

// Runtime catalogs are data, never executable configuration. Every model, alias,
// price sheet and routing target is checked before one field can affect a dollar or
// an upstream request. A malformed refresh is ignored and the last-good/bundled
// catalog stays active.
function validateCatalogDocument(doc) {
  const errors = [];
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) {
    return { ok: false, errors: ['document must be an object'] };
  }
  if (doc.schema_version !== 1) errors.push('schema_version must be 1');
  if (!validDay(doc.as_of)) errors.push('as_of must be a real YYYY-MM-DD date');
  if (!Array.isArray(doc.models) || doc.models.length < 1 || doc.models.length > 2000) {
    errors.push('models must contain 1-2000 entries');
  }

  const names = new Map();
  for (const [index, entry] of (Array.isArray(doc.models) ? doc.models : []).entries()) {
    const label = 'models[' + index + ']';
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
      errors.push(label + ' must be an object');
      continue;
    }
    if (!MODEL_ID_RE.test(String(entry.id || ''))) errors.push(label + '.id is invalid');
    if (!FAMILY_RE.test(String(entry.family || ''))) errors.push(label + '.family is invalid');
    if (!TIERS.includes(entry.tier)) errors.push(label + '.tier is invalid');
    validateRateSheet(entry, label, errors, true);
    if (entry.aliases != null && !Array.isArray(entry.aliases)) errors.push(label + '.aliases must be an array');
    if (entry.longContext != null) {
      validateRateSheet(entry.longContext, label + '.longContext', errors, true);
      if (!Number.isInteger(entry.longContext.over) || entry.longContext.over < 1) {
        errors.push(label + '.longContext.over must be a positive integer');
      }
    }
    if (entry.window != null) {
      validateRateSheet(entry.window, label + '.window', errors, true);
      if (entry.window.from != null && !validDay(entry.window.from)) errors.push(label + '.window.from is invalid');
      if (entry.window.until != null && !validDay(entry.window.until)) errors.push(label + '.window.until is invalid');
      if (validDay(entry.window.from) && validDay(entry.window.until)
          && entry.window.from > entry.window.until) {
        errors.push(label + '.window.from must not be after .until');
      }
    }
    if (entry.speed != null) {
      if (!entry.speed || typeof entry.speed !== 'object' || Array.isArray(entry.speed)
          || !entry.speed.fast) errors.push(label + '.speed.fast is required');
      else validateRateSheet(entry.speed.fast, label + '.speed.fast', errors, true);
    }
    if (typeof entry.routingEligible !== 'boolean') errors.push(label + '.routingEligible must be boolean');
    const aliases = Array.isArray(entry.aliases) ? entry.aliases : [];
    for (const name of [entry.id, ...aliases]) {
      if (!MODEL_ID_RE.test(String(name || ''))) {
        errors.push(label + ' has an invalid alias');
        continue;
      }
      const key = canonical(name);
      if (names.has(key) && names.get(key) !== entry) {
        errors.push('duplicate canonical model id or alias: ' + key);
      } else names.set(key, entry);
    }
  }

  if (!doc.route_targets || typeof doc.route_targets !== 'object' || Array.isArray(doc.route_targets)) {
    errors.push('route_targets must be an object');
  } else {
    for (const [family, targets] of Object.entries(doc.route_targets)) {
      if (!FAMILY_RE.test(family) || !targets || typeof targets !== 'object' || Array.isArray(targets)) {
        errors.push('route_targets.' + family + ' must be an object');
        continue;
      }
      for (const tier of TIERS) {
        const id = targets[tier];
        const entry = names.get(canonical(id));
        if (!MODEL_ID_RE.test(String(id || ''))) errors.push('route_targets.' + family + '.' + tier + ' is invalid');
        else if (!entry) errors.push('route_targets.' + family + '.' + tier + ' is not catalogued');
        else if (entry.family !== family) errors.push('route_targets.' + family + '.' + tier + ' crosses families');
        else if (entry.tier !== tier) {
          const publishedTier = doc.models.some((model) => model.family === family && model.tier === tier);
          const reviewedMissingTierFallback = TIERS.indexOf(entry.tier) < TIERS.indexOf(tier)
            && !publishedTier;
          if (!reviewedMissingTierFallback) {
            errors.push('route_targets.' + family + '.' + tier + ' is an unsafe tier substitution');
          }
        }
        if (entry && entry.family === family && entry.routingEligible === false) {
          errors.push('route_targets.' + family + '.' + tier + ' is not approved for routing');
        }
      }
    }
  }
  const targets = doc.route_targets;
  const representative = doc.representative;
  const targetFamilies = targets && typeof targets === 'object' && !Array.isArray(targets)
    ? Object.keys(targets) : [];
  const representativeMatches = representative && typeof representative === 'object'
    && !Array.isArray(representative)
    && Object.keys(representative).length === targetFamilies.length
    && targetFamilies.every((family) => {
      const row = representative[family];
      const tierRow = targets[family];
      return row && typeof row === 'object' && !Array.isArray(row)
        && Object.keys(row).length === 3
        && row.cheap === tierRow.haiku && row.mid === tierRow.sonnet && row.top === tierRow.opus;
    });
  if (!representativeMatches) errors.push('representative must exactly project route_targets');
  return { ok: errors.length === 0, errors };
}

function runtimeCatalogPath(env = process.env) {
  return env.CHEAPER_CATALOG_FILE
    ? path.resolve(env.CHEAPER_CATALOG_FILE)
    : path.join(os.homedir(), '.cheaper', 'catalog', 'current.json');
}

function loadRuntimeCatalog(env = process.env) {
  const fallback = {
    as_of: BUNDLED_CATALOG_AS_OF, models: BUNDLED_CATALOG, route_targets: null,
    source: 'bundled', path: null, error: null,
  };
  if (['1', 'true'].includes(String(env.CHEAPER_CATALOG_DISABLE_RUNTIME || '').toLowerCase())) return fallback;
  const file = runtimeCatalogPath(env);
  try {
    const stat = fs.statSync(file);
    if (!stat.isFile() || stat.size < 1 || stat.size > CATALOG_MAX_BYTES) throw new Error('catalog file size is invalid');
    const doc = JSON.parse(fs.readFileSync(file, 'utf8'));
    const checked = validateCatalogDocument(doc);
    if (!checked.ok) throw new Error(checked.errors.join('; '));
    if (doc.as_of < BUNDLED_CATALOG_AS_OF) throw new Error('catalog is older than the bundled floor');
    return {
      as_of: doc.as_of,
      models: JSON.parse(JSON.stringify(doc.models)),
      route_targets: JSON.parse(JSON.stringify(doc.route_targets)),
      source: env.CHEAPER_CATALOG_FILE ? 'operator-file' : 'official-repository',
      path: file,
      error: null,
    };
  } catch (error) {
    if (fs.existsSync(file)) fallback.error = String(error && error.message || error);
    return fallback;
  }
}

const ACTIVE_CATALOG = loadRuntimeCatalog();
const CATALOG_AS_OF = ACTIVE_CATALOG.as_of;
const CATALOG = ACTIVE_CATALOG.models;

// Normalize a model id for matching: lowercase, strip a provider/deployment prefix
// (`anthropic.claude-opus-5`, `us.anthropic.claude-...`, `openai/gpt-5`), drop a
// trailing dated snapshot (`-20251001`) or Vertex `@`-version, and unify `.` vs `-`
// so `claude-opus-4-8`, `claude-opus-4.8`, and `claude-opus-4-8-20260101` all match.
function normalizeId(modelId) {
  let m = String(modelId || '').toLowerCase().trim();
  if (!m) return '';
  m = m.replace(/^[a-z0-9_-]+\//, '');            // openrouter/vendor prefix
  m = m.replace(/^(?:[a-z]{2}\.|global\.)?anthropic\./, ''); // bedrock / cross-region / global
  m = m.replace(/@\d{8}$/, '');                     // vertex @20251101
  m = m.replace(/-\d{8}$/, '');                     // dated snapshot
  m = m.replace(/-(?:latest|preview|exp)$/, '');
  return m;
}

// Canonical form for comparison. Providers are inconsistent about `.` vs `-`
// (`gpt-5.6-sol` vs `claude-opus-4-8`), so both collapse to `-`.
function canonical(id) {
  return normalizeId(id).replace(/\./g, '-');
}

// Matching is EXACT (after normalization), never by prefix.
//
// This is load-bearing, so it is worth stating why. An earlier version resolved by
// longest-prefix match, which meant an id the catalog had never seen silently
// inherited a sibling's rate: `claude-opus-4-9` matched `claude-opus-4` and priced a
// hypothetical new Opus at the RETIRED $15/$75 — a 3x overstatement, and the exact
// shape of the incident this catalog was built to prevent. `claude-sonnet-5-2` would
// likewise inherit a promotional window it was never granted.
//
// Prefix matching also makes the module's core honesty rule unreachable: almost
// nothing is ever "unrecognized" if every new id can latch onto an old one, so
// "unknown => unpriceable" never fires. Worse, a prefix hit produces no catalog
// change, so no diff, review, or alarm can ever see it.
//
// Exact matching fails CLOSED: an unrecognized id is unpriceable and contributes $0.
// That is visible and self-correcting. A silently-wrong rate is neither.
//
// Legitimate spelling variants are handled two ways, both explicit:
//   - normalizeId() strips provider prefixes and dated snapshots, so
//     `us.anthropic.claude-opus-5-20260101` canonicalizes to `claude-opus-5`.
//   - an entry may declare `aliases: [...]` for alternate ids it genuinely covers.
// Anything else must be added to the catalog deliberately.
function entryMatches(candidateCanonical, entry) {
  if (canonical(entry.id) === candidateCanonical) return true;
  for (const a of entry.aliases || []) {
    if (canonical(a) === candidateCanonical) return true;
  }
  return false;
}

// Today, UTC, as YYYY-MM-DD. Used as the pricing date when a caller does not supply
// one — see the note on resolveModel() for why this must NOT default to CATALOG_AS_OF.
function todayUTC() {
  return new Date().toISOString().slice(0, 10);
}

// A promotional window is half-open on the right in the sense that `until` is the last
// day the promo price applies; the day after, standard rates resume.
function inWindow(win, at) {
  if (!win || !at) return false;
  if (win.from && at < win.from) return false;
  if (win.until && at > win.until) return false;
  return true;
}

// Resolve a model id to its catalog entry, or null when we cannot price it honestly.
//
// `opts.at` (YYYY-MM-DD) is the date to price AT, and it matters:
//
//   - Retrospective work (peek, the tagline) must price each call on the date that
//     call actually happened, so a session from inside a promotional window keeps the
//     promotional rate forever and a later one does not.
//   - Prospective work prices at today.
//
// It deliberately does NOT default to CATALOG_AS_OF. A frozen default means a window
// that has expired in the real world stays open forever in the code: Gemini 3.8 Flash's
// introductory pricing ends 2026-12-31, and with a CATALOG_AS_OF default every surface
// would keep quoting $0.75/$3.75 instead of $1.50/$7.50 — a silent 50% understatement
// that no catalog update would fix, because the bug is in the date, not the rates.
// Defaulting to today means known future transitions happen on schedule even if the
// catalog itself is not refreshed. (Rates that change WITHOUT a scheduled window still
// need a catalog refresh; that is what the staleness signal is for.)
function resolveModel(modelId, opts) {
  // PROVIDER-QUALIFIED ids (`openrouter:` / `hf:` / `tgi:`), stored by the gateway's
  // provider mounts. Mirrors pricing.py::resolve_model: OpenRouter forwards vendor ids
  // at the vendor's list price, so the reviewed catalog answers first and the provider's
  // own dated sheet only fills SKUs the catalog does not carry; HF and TGI never consult
  // the vendor catalog. See provider_prices.js.
  if (typeof modelId === 'string' && modelId.includes(':')) {
    const { provider, rest } = providerPrices.splitMarker(modelId);
    if (provider) {
      if (provider === 'openrouter') {
        const ent = resolveModel(rest, opts);
        if (ent) return ent;
      }
      return providerPrices.resolveProvider(provider, rest, (opts && opts.at) || todayUTC());
    }
  }
  const cand = canonical(modelId);
  if (!cand) return null;
  let best = null;
  for (const entry of CATALOG) {
    if (entryMatches(cand, entry)) { best = entry; break; }
  }
  if (!best) return null;
  const at = (opts && opts.at) || todayUTC();
  // A live promotional window overrides the standard rates for the fields it names.
  if (inWindow(best.window, at)) {
    const { from, until, ...promo } = best.window;
    return Object.assign({}, best, promo, { promotional: true });
  }
  return best;
}

// Effective per-token rates for one call, after applying the rules that depend on the
// call itself rather than the model: long-context tiers (priced on input size),
// fast/premium speed SKUs, and batch/priority service tiers.
//   ctx: { inputTokens, speed, serviceTier }
function ratesFor(entry, ctx) {
  if (!entry) return null;
  const c = ctx || {};
  let r = { in: entry.in, out: entry.out, cacheRead: entry.cacheRead,
            cacheWrite: entry.cacheWrite, cacheWrite1h: entry.cacheWrite1h };

  // Long-context tier: providers price the WHOLE request at the higher rate once the
  // prompt crosses the threshold, so this replaces the rates rather than blending.
  const lc = entry.longContext;
  if (lc && (c.inputTokens || 0) > lc.over) {
    r.in = lc.in; r.out = lc.out;
    if (lc.cacheRead != null) r.cacheRead = lc.cacheRead;
    if (r.cacheWrite != null) r.cacheWrite = lc.in * (entry.cacheWrite / entry.in);
    if (r.cacheWrite1h != null) r.cacheWrite1h = lc.in * (entry.cacheWrite1h / entry.in);
  }

  // Premium-latency SKU (Anthropic fast mode) is a different published price.
  if (c.speed === 'fast' && entry.speed && entry.speed.fast) {
    const f = entry.speed.fast;
    const scale = f.in / r.in;
    r = { in: f.in, out: f.out,
          cacheRead: r.cacheRead != null ? r.cacheRead * scale : undefined,
          cacheWrite: r.cacheWrite != null ? r.cacheWrite * scale : undefined,
          cacheWrite1h: r.cacheWrite1h != null ? r.cacheWrite1h * scale : undefined };
  }

  // Batch is half price everywhere it exists; priority carries a premium. Anything
  // else (including the usual "standard") is the list rate.
  const tierMult = c.serviceTier === 'batch' ? 0.5
    : c.serviceTier === 'priority' ? 1.8 : 1;
  if (tierMult !== 1) {
    for (const k of ['in', 'out', 'cacheRead', 'cacheWrite', 'cacheWrite1h']) {
      if (r[k] != null) r[k] *= tierMult;
    }
  }

  // Fall back only WITHIN a model's own published sheet: a provider that sells no
  // cache discount bills cache traffic at its input rate. Never borrow another
  // model's number.
  if (r.cacheRead == null) r.cacheRead = r.in;
  if (r.cacheWrite == null) r.cacheWrite = r.in;
  if (r.cacheWrite1h == null) r.cacheWrite1h = r.cacheWrite;
  return r;
}

module.exports = {
  CATALOG, CATALOG_AS_OF, ACTIVE_CATALOG,
  BUNDLED_CATALOG, BUNDLED_CATALOG_AS_OF,
  ANTHROPIC_CACHE, CATALOG_MAX_BYTES,
  validateCatalogDocument, runtimeCatalogPath, loadRuntimeCatalog,
  resolveModel, ratesFor, normalizeId, todayUTC,
};
