"""Deterministic statistical Meta Ads AI Advisor generating clear, honest action verdicts (1 card per active ad)."""

import statistics
from typing import Any


def _sym(currency: str) -> str:
    return "₹" if (currency or "INR").upper() == "INR" else f"{currency} "


def generate_active_ad_suggestions(
    *,
    active_campaigns: list[dict[str, Any]],
    active_ads: list[dict[str, Any]],
    active_videos: list[dict[str, Any]],
    currency: str = "INR",
    target_cpl: float = 0.0,
    min_sample_spend: float = 500.0,
) -> list[dict[str, Any]]:
    """Produce exactly ONE actionable suggestion card per currently ACTIVE ad.

    - Skips already PAUSED ads.
    - Combines multiple signals (e.g. Scale Winner + Fix Hook) onto the same card.
    - Evaluates Awareness/Reach campaigns on CPM/Reach/Hook/Hold instead of lead count.
    """
    sym = _sym(currency)
    total_spend = sum(float(c.get("spend") or 0.0) for c in active_campaigns)
    total_leads = sum(int(c.get("leads") or 0) for c in active_campaigns)

    camp_objectives = {
        str(c.get("id") or ""): str(c.get("objective") or "").upper()
        for c in active_campaigns
    }
    camp_names = {
        str(c.get("id") or ""): str(c.get("name") or "")
        for c in active_campaigns
    }

    positive_cpls = [
        float(a["cpl"])
        for a in active_ads
        if camp_objectives.get(str(a.get("campaign_id") or ""), "")
        not in ("OUTCOME_AWARENESS", "OUTCOME_REACH", "BRAND_AWARENESS")
        and a.get("cpl") is not None
        and float(a["cpl"]) > 0
        and int(a.get("leads") or 0) >= 1
    ]
    benchmark_cpl = (
        float(target_cpl)
        if target_cpl and target_cpl > 0
        else (statistics.median(positive_cpls) if positive_cpls else 0.0)
    )

    suggestions: list[dict[str, Any]] = []
    video_by_ad = {v["ad_id"]: v for v in active_videos}

    for ad in active_ads:
        eff_st = str(ad.get("effective_status") or "ACTIVE").upper()
        if eff_st != "ACTIVE":
            continue

        aid = str(ad.get("id") or "")
        cid = str(ad.get("campaign_id") or "")
        cname = camp_names.get(cid, "")
        name = str(ad.get("name") or aid)
        spend = float(ad.get("spend") or 0.0)
        imp = int(ad.get("impressions") or 0)
        ctr = float(ad.get("ctr") or 0.0)
        leads = int(ad.get("leads") or 0)
        cpl = float(ad["cpl"]) if ad.get("cpl") is not None else None
        spend_share = round((spend / total_spend) * 100.0, 1) if total_spend > 0 else 0.0
        lead_share = round((leads / total_leads) * 100.0, 1) if total_leads > 0 else 0.0
        vid = video_by_ad.get(aid)
        hook = float(vid.get("hook_rate_pct") or 0.0) if vid else 0.0
        hold = float(vid.get("hold_rate_pct") or 0.0) if vid else 0.0
        v3s = int(vid.get("video_3s_views") or 0) if vid else 0

        def _base_card(
            *,
            verdict: str,
            confidence: str,
            severity: str,
            headline: str,
            recommendation: str,
            secondary_verdicts: list[str] | None = None,
            extra_notes: list[str] | None = None,
        ) -> dict[str, Any]:
            return {
                "entity_level": "ad",
                "entity_id": aid,
                "entity_name": name,
                "campaign_id": cid,
                "campaign_name": cname,
                "verdict": verdict,
                "secondary_verdicts": secondary_verdicts or [],
                "confidence": confidence,
                "severity": severity,
                "spend": round(spend, 2),
                "leads": leads,
                "cpl": cpl,
                "spend_share_pct": spend_share,
                "lead_share_pct": lead_share,
                "headline": headline,
                "recommendation": recommendation,
                "extra_notes": extra_notes or [],
            }

        if spend < min_sample_spend:
            suggestions.append(
                _base_card(
                    verdict="learning_wait",
                    confidence="needs_more_data",
                    severity="info",
                    headline=f"Still learning ({sym}{spend:.0f} spent so far)",
                    recommendation=(
                        f"Data is still early (below {sym}{min_sample_spend:.0f} minimum spend). "
                        "Let this ad run a bit longer before pausing or scaling."
                    ),
                )
            )
            continue

        # Objective-aware: Awareness / Reach ads
        parent_obj = camp_objectives.get(cid, "")
        if parent_obj in ("OUTCOME_AWARENESS", "OUTCOME_REACH", "BRAND_AWARENESS"):
            cpm = round((spend / imp) * 1000.0, 2) if imp > 0 else 0.0
            if vid and imp >= 1000 and hook < 20.0:
                suggestions.append(
                    _base_card(
                        verdict="fix_hook",
                        confidence="high",
                        severity="warning",
                        headline=f"Awareness video — weak hook ({hook}%)",
                        recommendation=(
                            f"Campaign goal is Awareness (CPM {sym}{cpm:.1f}). "
                            "Improve the first 3 seconds so more people stop scrolling."
                        ),
                    )
                )
            elif vid and v3s >= 200 and hold < 25.0:
                suggestions.append(
                    _base_card(
                        verdict="fix_hold",
                        confidence="high",
                        severity="warning",
                        headline=f"Awareness video — low hold ({hold}%)",
                        recommendation=(
                            f"Campaign goal is Awareness (CPM {sym}{cpm:.1f}). "
                            "Tighten the opening message to hold attention past 15s."
                        ),
                    )
                )
            else:
                suggestions.append(
                    _base_card(
                        verdict="awareness_ok",
                        confidence="high",
                        severity="success",
                        headline=f"Awareness delivery healthy (CPM {sym}{cpm:.1f})",
                        recommendation=(
                            f"Reach-focused campaign ({imp:,} impressions). "
                            "Evaluated on CPM & video retention rather than lead count."
                        ),
                    )
                )
            continue

        # Lead / WhatsApp ads with 0 leads
        if leads == 0:
            if ctr >= 1.5 or hook >= 25.0:
                suggestions.append(
                    _base_card(
                        verdict="good_views_no_leads",
                        confidence="high",
                        severity="warning",
                        headline=f"Good engagement, 0 leads ({sym}{spend:.0f} spent)",
                        recommendation=(
                            f"People are clicking/watching (CTR {ctr}%{f', Hook {hook}%' if vid else ''}), "
                            "but not converting. Check the CTA, lead form friction, or landing page."
                        ),
                    )
                )
            else:
                suggestions.append(
                    _base_card(
                        verdict="pause_waste",
                        confidence="high",
                        severity="danger",
                        headline=f"Pause candidate — {sym}{spend:.0f} spent, 0 leads",
                        recommendation=(
                            f"This ad used {spend_share}% of active spend with zero leads. "
                            "Consider pausing it to stop wasted budget."
                        ),
                    )
                )
            continue

        # Collect primary lead verdict + optional secondary video note (1 card per ad!)
        primary_verdict: str | None = None
        primary_severity = "success"
        primary_headline = ""
        primary_rec = ""
        secondary_verdicts: list[str] = []
        extra_notes: list[str] = []

        if benchmark_cpl > 0 and cpl is not None:
            if cpl <= benchmark_cpl * 0.85 and leads >= 3:
                primary_verdict = "scale_winner"
                primary_severity = "success"
                primary_headline = f"Winner — {leads} leads at {sym}{cpl:.0f} CPL"
                primary_rec = (
                    f"Beating benchmark ({sym}{benchmark_cpl:.0f}) with {lead_share}% of leads "
                    f"from {spend_share}% of spend. You can test a gradual +15–20% budget bump."
                )
            elif cpl > benchmark_cpl * 1.30:
                primary_verdict = "high_cpl"
                primary_severity = "warning"
                primary_headline = f"High CPL — {sym}{cpl:.0f} vs {sym}{benchmark_cpl:.0f} target"
                primary_rec = (
                    f"Cost per lead is above benchmark ({spend_share}% spend, {lead_share}% leads). "
                    "Review creative/audience or pause if trend continues."
                )

        if vid and imp >= 1000 and hook < 20.0:
            hook_note = (
                f"Weak opening hook ({hook}% Hook Rate) — test a stronger first 3 seconds to lower CPL further."
            )
            if primary_verdict is None:
                primary_verdict = "fix_hook"
                primary_severity = "warning"
                primary_headline = f"Weak opening hook ({hook}% Hook Rate)"
                primary_rec = hook_note
            else:
                secondary_verdicts.append("fix_hook")
                extra_notes.append(hook_note)
        elif vid and v3s >= 200 and hold < 25.0:
            hold_note = (
                f"Drop-off after 3s ({hold}% Hold Rate) — tighten the intro and show value faster."
            )
            if primary_verdict is None:
                primary_verdict = "fix_hold"
                primary_severity = "warning"
                primary_headline = f"Drop-off after 3s ({hold}% Hold Rate)"
                primary_rec = hold_note
            else:
                secondary_verdicts.append("fix_hold")
                extra_notes.append(hold_note)

        if primary_verdict is not None:
            suggestions.append(
                _base_card(
                    verdict=primary_verdict,
                    confidence="high",
                    severity=primary_severity,
                    headline=primary_headline,
                    recommendation=primary_rec,
                    secondary_verdicts=secondary_verdicts,
                    extra_notes=extra_notes,
                )
            )

    order = {"danger": 0, "warning": 1, "success": 2, "info": 3}
    suggestions.sort(key=lambda s: (order.get(s["severity"], 4), -float(s["spend"])))
    return suggestions
