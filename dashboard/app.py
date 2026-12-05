from __future__ import annotations

import inspect
import logging
import sqlite3
import math
import ast
import textwrap
import json
import random
from copy import deepcopy
from datetime import date, timedelta, timezone, datetime
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import streamlit as st


DB = Path(__file__).resolve().parent.parent / "inventory.db"
BLUE = "#376B99"
TEAL = "#287F88"
AMBER = "#AC7828"
NAVY = "#142B46"
MISSING = object()
LOG = logging.getLogger("inventorykit.dashboard")

PAGES = {
    "GESTIÓN": ["Resumen", "Productos", "Movimientos", "Ajustes y alertas", "Historial", "Consultas avanzadas"],
    "ANÁLISIS": ["Ventas y demanda", "Stock y rotación", "Valor y ABC", "Reposición", "Fuentes de datos"],
}

CSS = """
<style>
:root {
  --ik-bg:#f5f7fb;
  --ik-bg-soft:#edf3f8;
  --ik-surface:#ffffff;
  --ik-surface-soft:#fbfcfe;
  --ik-line:#dfe8f0;
  --ik-line-soft:#ebf1f6;
  --ik-navy:#17324b;
  --ik-blue:#2d628d;
  --ik-blue-soft:#e8f0f7;
  --ik-teal:#168676;
  --ik-amber:#c78a22;
  --ik-muted:#557085;
  color-scheme:light;
}
.stApp {
  background:
    radial-gradient(circle at 12% 14%, #eaf3f9 0, #eaf3f900 23%),
    radial-gradient(circle at 88% 18%, #eef6f1 0, #eef6f100 19%),
    linear-gradient(180deg,#f8fbfd 0%, #f3f7fa 44%, #f5f7fb 100%)!important;
  color:var(--ik-navy)!important;
  font-family:Inter, "Segoe UI", Arial, sans-serif;
}
[data-testid="stAppViewContainer"], [data-testid="stMain"] {background:transparent!important;color:var(--ik-navy)!important;}
[data-testid="stHeader"] {
  background:rgba(247,250,252,.85)!important;
  backdrop-filter:blur(12px);
  border-bottom:1px solid #ecf2f7;
  height:2.45rem;
}
[data-testid="stToolbar"] {visibility:hidden;}
.block-container,[data-testid="stMainBlockContainer"] {max-width:1536px;padding:3.15rem 2.35rem 2.8rem;}
[data-testid="stMain"] [data-testid="stVerticalBlock"] {gap:1.08rem;}
[data-testid="stMain"] :is(h1,h2,h3,h4,p,label,[data-testid="stWidgetLabel"]) {color:var(--ik-navy)!important;}
[data-testid="stMain"] [data-testid="stWidgetLabel"] p {font-size:15px!important;font-weight:650;line-height:1.38;}
[data-testid="stMain"] [data-testid="stCaptionContainer"] p {color:var(--ik-muted)!important;font-size:13.5px!important;line-height:1.5;}
[data-testid="stMain"] h2 {font-size:23px;letter-spacing:-.03em;}
[data-testid="stMain"] h3 {font-size:19px;letter-spacing:-.022em;}
[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stMain"] [data-testid="stLayoutWrapper"]:has(> [data-testid="stVerticalBlock"][style*="border"]) {
  background:linear-gradient(180deg,#ffffff 0%, #fcfdff 100%)!important;
  border:1px solid rgba(220,231,240,.7)!important;
  border-radius:22px!important;
  box-shadow:0 18px 42px rgba(23,50,75,.045), 0 3px 12px rgba(23,50,75,.035);
}
[data-testid="stMain"] [data-testid="stForm"] {
  background:linear-gradient(180deg,#ffffff 0%, #fbfcfe 100%);
  border:1px solid rgba(220,231,240,.78)!important;
  border-radius:22px;
  box-shadow:0 10px 28px rgba(23,50,75,.028);
}
[data-testid="stMain"] [data-testid="stExpander"] {
  border:0!important;border-radius:15px;background:#f8fbfd;color:var(--ik-navy)!important;
  box-shadow:inset 0 0 0 1px #e6eef4;
}
[data-testid="stMain"] [data-testid="stExpander"] summary, [data-testid="stMain"] [data-testid="stExpander"] summary p {color:#36566f!important;}
[data-testid="stMain"] [data-baseweb="input"], [data-testid="stMain"] [data-baseweb="base-input"], [data-testid="stMain"] [data-baseweb="textarea"], [data-testid="stMain"] [data-baseweb="select"] > div {
  background:#ffffff!important;
  color:var(--ik-navy)!important;
  border-radius:14px!important;
  border-color:#d7e4ee!important;
  min-height:44px;
}
[data-testid="stMain"] input, [data-testid="stMain"] textarea, [data-testid="stMain"] [data-baseweb="select"] * {color:var(--ik-navy)!important;caret-color:var(--ik-blue);font-size:14px!important;}
[data-testid="stMain"] input::placeholder,[data-testid="stMain"] textarea::placeholder {color:#76899a!important;opacity:1;}
[data-testid="stMain"] [data-baseweb="input"]:focus-within,[data-testid="stMain"] [data-baseweb="textarea"]:focus-within,[data-testid="stMain"] [data-baseweb="select"] > div:focus-within {
  border-color:#9fc0d7!important;
  box-shadow:0 0 0 4px rgba(45,98,141,.10), 0 8px 16px rgba(45,98,141,.06);
}
[data-testid="stMain"] [data-testid="stNumberInput"] button {
  background:#f3f7fb!important;color:var(--ik-navy)!important;border-color:#d7e4ee!important;
}
[data-testid="stMain"] [data-testid="stNumberInput"] button svg,[data-testid="stMain"] [data-baseweb="select"] svg {fill:var(--ik-muted)!important;}
[data-testid="stMain"] [role="radiogroup"] {gap:10px!important;flex-wrap:wrap;}
[data-testid="stMain"] [role="radiogroup"] label {
  background:#ffffff!important;border:1px solid #dde8f0;border-radius:14px;padding:8px 14px;min-height:42px;transition:all .18s ease;
}
[data-testid="stMain"] [role="radiogroup"] label:has(input:checked) {
  background:linear-gradient(180deg,#ebf3fa 0%, #e5f4f0 100%)!important;
  border-color:#abd1c7;
  box-shadow:0 8px 16px rgba(22,134,118,.08);
}
[data-testid="stMain"] [role="radiogroup"] label p {color:var(--ik-navy)!important;font-size:14px!important;font-weight:650;}
[data-testid="stMain"] [role="radiogroup"] label:has(input:checked) p {color:#1b5a72!important;}
[data-testid="stMain"] [data-baseweb="radio"] > div:first-child {border-color:var(--ik-blue)!important;}
[data-testid="stMain"] [data-baseweb="checkbox"] p {color:var(--ik-navy)!important;}
[data-testid="stMain"] [data-baseweb="checkbox"] [role="checkbox"] {border-color:var(--ik-blue);border-radius:6px;}
[data-testid="stMain"] [data-testid="stSlider"] [role="slider"] {background:var(--ik-blue)!important;box-shadow:0 0 0 5px rgba(45,98,141,.12);}
[data-testid="stMain"] [data-testid="stSlider"] [data-testid="stTickBarMin"], [data-testid="stMain"] [data-testid="stSlider"] [data-testid="stTickBarMax"] {color:var(--ik-muted)!important;}
[data-testid="stMain"] [data-testid="stButton"] button,[data-testid="stMain"] [data-testid="stFormSubmitButton"] button {
  background:linear-gradient(180deg,#ffffff 0%, #f9fbfd 100%)!important;
  color:#265476!important;
  border:1px solid #d2e0ea!important;
  border-radius:14px!important;
  min-height:44px;
  font-weight:650;
  transition:all .18s ease;
  box-shadow:0 5px 16px rgba(23,50,75,.04);
}
[data-testid="stMain"] [data-testid="stButton"] button p,[data-testid="stMain"] [data-testid="stFormSubmitButton"] button p {color:inherit!important;font-size:14px;}
[data-testid="stMain"] button[kind="primary"], [data-testid="stMain"] button[kind="primaryFormSubmit"] {
  background:linear-gradient(135deg,#2d628d 0%, #2a6a8e 48%, #168676 100%)!important;
  color:#fff!important;
  border-color:transparent!important;
  box-shadow:0 14px 28px rgba(33,94,123,.18);
}
[data-testid="stMain"] button[kind="primary"] p,[data-testid="stMain"] button[kind="primaryFormSubmit"] p {color:#fff!important;}
[data-testid="stMain"] [data-testid="stButton"] button:hover,[data-testid="stMain"] [data-testid="stFormSubmitButton"] button:hover {
  box-shadow:0 8px 22px rgba(23,50,75,.10);
  transform:translateY(-1px);
}
[data-testid="stMain"] button:disabled {opacity:.52;transform:none!important;box-shadow:none!important;}
[data-testid="stMain"] [data-testid="stAlert"] {border-radius:16px!important;box-shadow:0 10px 22px rgba(23,50,75,.04)!important;}
[data-testid="stMain"] [data-testid="stAlert"] p {color:var(--ik-navy)!important;}
[data-testid="stMain"] hr {border-color:#ebf1f6!important;margin:.9rem 0;}
[data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"] {background:#fff!important;color:var(--ik-navy)!important;color-scheme:light;border-radius:14px;}
[data-baseweb="popover"] *, [role="listbox"] * {color:var(--ik-navy)!important;}
[data-baseweb="menu"] [role="option"]:hover,[role="listbox"] [role="option"]:hover {background:#eef5fa!important;}













.ik-brand {display:flex;align-items:center;gap:13px;padding:12px 3px 22px;}
.ik-mark {
  width:44px;height:44px;border-radius:16px;
  background:linear-gradient(145deg,#1aa18f 0%, #2f6a92 100%);
  display:grid;place-items:center;flex-shrink:0;
  box-shadow:0 12px 28px rgba(9,34,50,.30);
}
.ik-brand-name {font-size:20px;font-weight:760;color:#fff;letter-spacing:-.03em;}
.ik-brand-sub {font-size:12.5px;color:#b8ccdd;margin-top:2px;}

.ik-footer {font-size:11px;line-height:1.68;color:#b8ccdd;padding-top:10px;}
.ik-topline {display:flex;align-items:center;justify-content:space-between;gap:14px;color:#617c91;font-size:13.2px;flex-wrap:wrap;}
.ik-hero {
  position:relative;
  overflow:hidden;
  border-radius:24px;
  padding:1.3rem 1.45rem 1.2rem;
  background:linear-gradient(135deg, rgba(255,255,255,.98) 0%, rgba(246,250,253,.98) 58%, rgba(238,247,249,.96) 100%);
  border:1px solid rgba(225,235,242,.88);
  box-shadow:0 18px 38px rgba(23,50,75,.05);
  margin-top:.15rem;
}
.ik-hero::before {
  content:"";
  position:absolute; inset:auto -60px -70px auto;
  width:220px;height:220px;border-radius:50%;
  background:radial-gradient(circle, rgba(45,98,141,.12) 0%, rgba(45,98,141,0) 68%);
}
.ik-hero::after {
  content:"";
  position:absolute; inset:-65px auto auto -55px;
  width:180px;height:180px;border-radius:50%;
  background:radial-gradient(circle, rgba(22,134,118,.10) 0%, rgba(22,134,118,0) 70%);
}
.ik-hero h1 {font-size:clamp(31px,2.65vw,39px)!important;line-height:1.12;letter-spacing:-.04em;font-weight:780;margin:0 0 8px;padding:0;color:var(--ik-navy)!important;position:relative;z-index:1;}
.ik-hero p {font-size:15.5px!important;color:var(--ik-muted)!important;margin:0;line-height:1.52;max-width:900px;position:relative;z-index:1;}
.ik-tag {display:inline-flex;align-items:center;gap:7px;font-size:11.3px;font-weight:760;border-radius:999px;padding:8px 12px;background:#e6f4ee;color:#146953;white-space:nowrap;box-shadow:0 7px 16px rgba(20,105,83,.06);}
.ik-demo {background:#fff2dd;color:#8b5810;box-shadow:0 7px 16px rgba(139,88,16,.07);}
.ik-dot {width:7px;height:7px;background:currentColor;border-radius:100%;display:inline-block;box-shadow:0 0 0 4px rgba(255,255,255,.24);}
.ik-kpi {
  background:linear-gradient(180deg,#ffffff 0%, #fbfcfe 100%);
  border:1px solid rgba(223,232,240,.78);
  border-radius:20px;
  padding:18px 18px 17px;
  min-height:128px;
  box-shadow:0 16px 30px rgba(23,50,75,.045), 0 2px 10px rgba(23,50,75,.03);
  position:relative;
  overflow:hidden;
}
.ik-kpi::before {
  content:"";
  position:absolute; inset:0 auto auto 0;
  width:100%;height:3px;
  background:linear-gradient(90deg, rgba(45,98,141,.9) 0%, rgba(22,134,118,.8) 100%);
  opacity:.55;
}
.ik-kpi-top {display:flex;justify-content:space-between;align-items:center;gap:10px;}
.ik-kpi-label {color:#5d7688;font-size:13.5px;font-weight:670;line-height:1.38;}
.ik-kpi-icon {width:34px;height:34px;background:linear-gradient(180deg,#f4f8fb 0%, #edf4f8 100%);display:grid;place-items:center;border-radius:12px;flex-shrink:0;box-shadow:inset 0 0 0 1px #e4edf4;}
.ik-kpi-value {color:var(--ik-navy);font-size:clamp(24px,2.45vw,35px);font-weight:780;letter-spacing:-.04em;line-height:1.15;margin:9px 0 6px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;}
.ik-kpi-note {font-size:12.6px;color:var(--ik-muted);line-height:1.48;}
.ik-section {font-size:18.5px;font-weight:740;color:var(--ik-navy);letter-spacing:-.025em;margin:1px 0 4px;line-height:1.35;}
.ik-sub {font-size:13.5px;color:var(--ik-muted);line-height:1.5;margin-bottom:6px;}
.ik-empty {background:linear-gradient(180deg,#f8fbfd 0%, #f3f7fa 100%);border-radius:16px;padding:28px 18px;text-align:center;color:var(--ik-muted);font-size:14px;box-shadow:inset 0 0 0 1px #e8eef3;}
.ik-table-wrap {overflow:auto;border-radius:16px;background:#fff;max-width:100%;scrollbar-color:#b7c8d7 #f4f7fa;box-shadow:inset 0 0 0 1px #e9eff5;}
.ik-table {border-collapse:separate;border-spacing:0;width:100%;font-size:13.8px;color:#243d53;line-height:1.45;font-variant-numeric:tabular-nums;}
.ik-table thead {position:sticky;top:0;z-index:1;}
.ik-table th {background:linear-gradient(180deg,#f5f9fc 0%, #edf4f8 100%);color:#456278;font-size:12.4px;font-weight:760;padding:13px 14px;text-align:left;white-space:normal;border:0;}
.ik-table td {padding:12px 14px;border:0;border-bottom:1px solid #edf2f6;white-space:normal;min-width:56px;overflow-wrap:anywhere;}
.ik-table tbody tr:nth-child(even) {background:#fafcfe;}
.ik-table tbody tr:hover {background:#eef6fb;}
.ik-table .ik-num {text-align:right;white-space:nowrap;}
.ik-pill {display:inline-block;border-radius:999px;padding:5px 10px;font-size:12px;font-weight:700;white-space:nowrap;box-shadow:inset 0 0 0 1px rgba(255,255,255,.32);}
.ik-legend {display:flex;flex-wrap:wrap;gap:10px 18px;font-size:13px;color:var(--ik-muted);margin:8px 0 2px;}
.ik-legend span {display:inline-flex;align-items:center;gap:6px;background:#fff;border:1px solid #e6eef4;border-radius:999px;padding:6px 11px;box-shadow:0 5px 12px rgba(23,50,75,.035);}
.ik-legend i {width:10px;height:10px;display:inline-block;border-radius:4px;}
@media(max-width:1100px){.block-container,[data-testid="stMainBlockContainer"]{padding-left:1.15rem;padding-right:1.15rem}.ik-kpi{padding:14px}.ik-kpi-value{font-size:25px}.ik-hero{padding:1.05rem 1.1rem}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}

[data-testid="stMain"] [role="radiogroup"] label * {color:var(--ik-navy)!important;}
[data-testid="stMain"] [data-testid="stCode"] {border-radius:16px;overflow:hidden;box-shadow:inset 0 0 0 1px #e4edf4;}
[data-testid="stMain"] [data-testid="stCode"] pre {background:#eef4f8!important;color:var(--ik-navy)!important;}
[data-testid="stMain"] [data-testid="stCode"] pre span {color:var(--ik-navy)!important;}


[data-testid="stMain"] [data-testid="stCheckbox"] {min-height:35px;}
[data-testid="stMain"] [data-testid="stCheckbox"] label * {color:var(--ik-navy)!important;}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] {background:#eef4f8!important;color:var(--ik-navy)!important;border-radius:15px;border:1px dashed #ccdbe7;}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] * {color:var(--ik-navy)!important;}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] button {background:#fff!important;border:1px solid #c9d8e4!important;border-radius:10px!important;}
[data-testid="stMain"] [data-testid="stNumberInput"] button:disabled {opacity:.5;}
[data-testid="stMain"] [data-testid="stTabs"] [role="tab"] {color:var(--ik-muted)!important;font-weight:660;border-radius:999px;padding-inline:12px;}
[data-testid="stMain"] [data-testid="stTabs"] [aria-selected="true"] {color:#245779!important;background:#edf4f8;}

/* Atelier: editorial surfaces, mineral hues and restrained contour artwork. */
:root {--ik-bg:#edf2f6;--ik-navy:#142b46;--ik-blue:#376b99;--ik-teal:#287f88;--ik-muted:#4c6478;--ik-line:#e1e8ed;}
.stApp {background:#edf2f6!important;background-image:radial-gradient(ellipse at 96% 8%,#deedf0 0%,transparent 42%),radial-gradient(ellipse at 25% 0%,#e6eaf3 0%,transparent 38%)!important;}
[data-testid="stHeader"] {background:rgba(237,242,246,.92)!important;border:0;}
[data-testid="stMain"] .block-container,[data-testid="stMainBlockContainer"] {padding:2.6rem clamp(1.1rem,3vw,2.7rem) 3rem;max-width:1500px;}
[data-testid="stMain"] [data-testid="stVerticalBlock"] {gap:1.15rem;}
[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stMain"] [data-testid="stVerticalBlock"][style*="border"],
[data-testid="stMain"] [data-testid="stLayoutWrapper"]:has(> [data-testid="stVerticalBlock"][style*="border"]) {
 background:#fff!important;border:1px solid #e0e8ed!important;border-radius:20px!important;
 box-shadow:0 8px 26px rgba(20,43,70,.048)!important;
}
[data-testid="stMain"] [data-testid="stForm"] {background:#fff;border-radius:18px;box-shadow:none;}
[data-testid="stMain"] [data-testid="stWidgetLabel"] p {font-size:14px!important;font-weight:650;}
[data-testid="stMain"] [data-baseweb="input"], [data-testid="stMain"] [data-baseweb="textarea"], [data-testid="stMain"] [data-baseweb="select"] > div {border-radius:11px!important;border-color:#d3e0e8!important;}
[data-testid="stMain"] [data-baseweb="select"] svg {color:#4c6478!important;}
[data-testid="stMain"] [data-testid="stButton"] button,[data-testid="stMain"] [data-testid="stFormSubmitButton"] button {border-radius:11px!important;box-shadow:none;min-height:44px;}
[data-testid="stMain"] button[kind="primary"], [data-testid="stMain"] button[kind="primaryFormSubmit"] {background:linear-gradient(115deg,#254e78,#287f88)!important;box-shadow:0 5px 14px #254e7820;}
[data-testid="stMain"] [data-testid="stButton"] button:hover,[data-testid="stMain"] [data-testid="stFormSubmitButton"] button:hover {transform:none;box-shadow:0 5px 14px #254e7818;}

[data-testid="stMain"] button:disabled {opacity:.65;}











.ik-brand {padding:11px 3px 15px;gap:11px;}
.ik-mark {background:linear-gradient(145deg,#79b4b8,#317f89 68%,#28577b);border-radius:13px;box-shadow:0 8px 22px #071c3166;}
.ik-brand-name {font-size:21px;letter-spacing:-.045em;}

.ik-footer {color:#b9d0e0;}
.ik-topline {font-size:13px;color:#496278;gap:8px;min-height:24px;}
.ik-hero {
 isolation:isolate;position:relative;overflow:hidden;display:flex;flex-direction:column;justify-content:center;
 min-height:112px;padding:23px 29px;border:0;border-radius:21px;
 background:linear-gradient(111deg,#142b46 0%,#224c70 57%,#286d7c 100%);
 box-shadow:0 14px 34px #173c5920;
}
.ik-hero[data-module="Resumen"] {min-height:148px;padding:29px 32px;background:linear-gradient(109deg,#142b46 0%,#28577e 62%,#2e7f89 100%);}
.ik-hero::before {inset:auto -32px -160px auto;width:420px;height:420px;background:radial-gradient(circle,#b3d7de26,transparent 69%);z-index:-1;}
.ik-hero::after {inset:-155px auto auto -70px;width:350px;height:350px;background:radial-gradient(circle,#b3c8ed12,transparent 70%);z-index:-1;}
.ik-hero-art {position:absolute;right:0;bottom:0;width:min(48%,560px);height:100%;opacity:1;z-index:-1;pointer-events:none;}
.ik-hero h1 {font-size:clamp(29px,2.5vw,38px)!important;color:#fff!important;line-height:1.08;font-weight:730;letter-spacing:-.04em;margin:0 0 8px;position:relative;z-index:1;}
[data-testid="stMain"] .ik-hero h1 {color:#fff!important;}
[data-testid="stMain"] .ik-hero p {color:#e2eff5!important;font-size:15.5px!important;line-height:1.5;max-width:60%;position:relative;z-index:1;}
.ik-tag {font-size:11px;letter-spacing:.035em;box-shadow:none;background:#deefe9;color:#145e4e;}
.ik-demo {background:#f3e6cc;color:#785018;}
.ik-kpi {border:1px solid #e1e8ed;border-radius:18px;min-height:134px;padding:17px 18px 16px;background:linear-gradient(128deg,#fff 62%,color-mix(in srgb,var(--ik-accent,#376b99) 7%,#fff));box-shadow:0 6px 20px #142b4609;isolation:isolate;}
.ik-kpi::before {inset:auto auto 0 18px;width:36px;height:3px;background:var(--ik-accent,#376b99);border-radius:3px 3px 0 0;opacity:.78;}
.ik-kpi-art {position:absolute;right:-22px;bottom:-13px;width:112px;height:80px;color:var(--ik-accent,#376b99);opacity:.13;pointer-events:none;z-index:-1;}
.ik-kpi-icon {background:color-mix(in srgb,var(--ik-accent,#376b99) 11%,#fff);box-shadow:none;border-radius:11px;width:34px;height:34px;}
.ik-kpi-label {font-size:14px;color:#4b6276;font-weight:650;}
.ik-kpi-note {font-size:13px;color:#4c6478;line-height:1.35;}
.ik-kpi-value {font-size:clamp(23px,2.15vw,34px);letter-spacing:-.045em;font-weight:740;overflow-wrap:anywhere;}
.ik-section {font-size:20px;line-height:1.3;color:#142b46;font-weight:720;letter-spacing:-.03em;}
.ik-sub {font-size:14px;color:#4c6478;margin-bottom:9px;}
.ik-sub:empty {display:none;}
.ik-empty {background:#f4f7f9;box-shadow:none;border:1px dashed #dce5ec;border-radius:15px;color:#4c6478;}
.ik-table-wrap {box-shadow:none;border:1px solid #e0e8ed;border-radius:12px;}
.ik-table {font-size:14px;line-height:1.45;}
.ik-table th {background:#edf3f7;font-size:13px;color:#38536b;font-weight:690;padding:12px 14px;}
.ik-table td {border-bottom:1px solid #eef2f5;padding:11px 14px;}
.ik-table tbody tr:last-child td {border-bottom:0;}
.ik-table .ik-date {min-width:106px;overflow-wrap:normal;word-break:normal;white-space:normal;}
.ik-table .ik-code {white-space:nowrap;overflow-wrap:normal;font-variant-numeric:tabular-nums;}
.ik-event {display:inline-flex;align-items:center;gap:6px;white-space:nowrap;font-weight:620;}
.ik-event i {display:inline-block;width:7px;height:7px;border-radius:50%;background:currentColor;flex:none;}
.ik-table tbody tr:nth-child(even) {background:#f9fbfc;}
.ik-table tbody tr:hover {background:#eef6f8;}
.ik-pill {font-weight:660;box-shadow:none;}
.ik-legend {justify-content:center;gap:7px 10px;margin-top:9px;}
.ik-legend span {padding:5px 9px;border:0;background:#f0f4f7;box-shadow:none;}
.ik-legend b {font-weight:700;color:#142b46;}
[data-testid="stMain"] [data-testid="stVegaLiteChart"] {border-radius:12px;overflow:hidden;}
[data-testid="stMain"] [data-testid="stCode"] pre {color:#142b46!important;}
@media(max-width:1100px){.ik-kpi-value{font-size:25px;}.ik-hero,.ik-hero[data-module="Resumen"]{padding:21px 23px;}.ik-hero-art{width:40%;opacity:.75;}[data-testid="stMain"] .ik-hero p{max-width:72%;}}
@media(max-width:700px){.ik-hero-art{display:none;}.ik-hero,.ik-hero[data-module="Resumen"]{min-height:0;}.ik-kpi-value{font-size:27px;}[data-testid="stMain"] .ik-hero p{max-width:100%;}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;}}


/* Sidebar: native radio groups reserve their own label and option geometry. */
[data-testid="stSidebar"] {background:linear-gradient(164deg,#14283f,#1c3b54 64%,#152d43)!important; border:0; box-shadow:4px 0 24px #142b460b;}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] {padding-top:.25rem;}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {gap:.65rem!important;}
[data-testid="stSidebar"] [data-testid="stRadio"] {margin:0!important;padding:7px 0 3px!important;display:flex!important;flex-direction:column!important;gap:8px!important;min-width:0;}
[data-testid="stSidebar"] [data-testid="stRadio"] [data-testid="stWidgetLabel"] {display:block!important;position:static!important;min-height:21px!important;height:auto!important;margin:0 0 3px!important;padding:0 9px!important;overflow:visible!important;}
[data-testid="stSidebar"] [data-testid="stRadio"] [data-testid="stWidgetLabel"] p {font-size:11px!important;letter-spacing:.14em;font-weight:720;color:#b9d0e0!important;line-height:20px!important;margin:0!important;}
[data-testid="stSidebar"] [role="radiogroup"] {display:flex!important;flex-direction:column!important;align-items:stretch!important;gap:4px!important;margin:0!important;padding:0!important;}
[data-testid="stSidebar"] [role="radiogroup"] label {box-sizing:border-box;position:relative!important;display:flex!important;align-items:center!important;min-height:37px!important;height:auto!important;margin:0!important;padding:8px 12px!important;border:0!important;border-radius:10px!important;background:transparent!important;color:#e3edf5!important;transform:none!important;transition:background .16s ease;cursor:pointer;}
[data-testid="stSidebar"] [role="radiogroup"] label p {color:inherit!important;font-size:14px!important;line-height:1.4!important;font-weight:550;margin:0!important;white-space:normal;}
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child:not(:last-child) {flex-shrink:0;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {background:linear-gradient(100deg,#326081,#326d7e)!important;color:#fff!important;box-shadow:inset 3px 0 #a6d8d7!important;}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {background:#ffffff12!important;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked):hover {background:#326d7e!important;}
[data-testid="stSidebar"] [role="radiogroup"] label:focus-within {outline:2px solid #9fcfd2;outline-offset:-2px;}
[data-testid="stSidebar"] :is(p,label,h1,h2,h3) {color:#e8eff5!important;}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {color:#c4d5e2!important;font-size:12px!important;line-height:1.5;}
[data-testid="stSidebar"] [data-baseweb="select"] > div {background:#edf4f7!important;border:1px solid #b8cedd!important;color:#142b46!important;border-radius:11px!important;min-height:40px;}
[data-testid="stSidebar"] [data-baseweb="select"] :is(input,span,div,p) {color:#142b46!important;}
[data-testid="stSidebar"] [data-baseweb="select"] svg {fill:#466781!important;color:#466781!important;}
[data-testid="stSidebar"] hr {border-color:#35536b!important;margin:8px 0!important;}
[data-testid="stMain"] button:focus-visible {outline:2px solid #287f88!important;outline-offset:3px;}
@media(prefers-reduced-motion:reduce){[data-testid="stSidebar"] *{transition:none!important;}}
</style>
"""

NAMES = {
    "id": "Código", "name": "Producto", "category": "Categoría", "description": "Descripción",
    "stock": "Stock", "minimum_stock": "Mínimo", "unit_cost": "Costo unitario",
    "lead_time_days": "Plazo (días)", "product_id": "Código", "timestamp": "Fecha UTC",
    "type": "Movimiento", "quantity": "Cantidad", "reason": "Motivo", "unit_price": "Precio unitario",
    "units_sold": "Unidades vendidas", "sales_count": "Ventas", "period": "Período",
    "revenue": "Ingresos", "inventory_value": "Valor del stock", "turnover": "Rotación",
    "average_stock": "Stock medio", "abc_class": "Clase ABC", "cumulative_percentage": "% acumulado",
    "daily_demand": "Demanda diaria", "reorder_point": "Punto de reposición",
    "restock_quantity": "Unidades a reponer", "stock_effect": "Variación de stock",
    "movement_count": "Movimientos", "units": "Unidades", "active": "Activo", "attributes": "Atributos",
}
MOVEMENT_LABELS = {
    "STOCK_RECEIVED": "Entrada", "STOCK_REMOVED": "Salida", "STOCK_ADJUSTED_IN": "Ajuste +",
    "STOCK_ADJUSTED_OUT": "Ajuste −", "PRODUCT_CREATED": "Alta", "PRODUCT_DELETED": "Baja",
}
SIGNS = {"STOCK_RECEIVED": 1, "STOCK_REMOVED": -1, "STOCK_ADJUSTED_IN": 1, "STOCK_ADJUSTED_OUT": -1}


def frame(value):
    if isinstance(value, pd.DataFrame):
        return value.copy()
    if isinstance(value, dict):
        return pd.DataFrame([value])
    if isinstance(value, (tuple, list)):
        return pd.DataFrame([x if isinstance(x, dict) else vars(x) for x in value])
    if value is None or value is MISSING:
        return pd.DataFrame()
    return pd.DataFrame([vars(value)])


def flatten(value):
    df = frame(value)
    if "product" in df.columns:
        for key in ("id", "name", "category", "description", "attributes"):
            if key not in df:
                df[key] = df["product"].map(lambda x: x.get(key) if isinstance(x, dict) else getattr(x, key, None))
        df = df.drop(columns="product")
    if "attributes" in df.columns:
        def decode(value):
            if isinstance(value, dict): return value
            if isinstance(value, str):
                try:
                    parsed = json.loads(value)
                    return parsed if isinstance(parsed, dict) else {}
                except (ValueError, TypeError): return {}
            return {}
        df["attributes"] = df["attributes"].map(decode)
        for key in ("unit_cost", "minimum_stock", "lead_time_days", "reason", "unit_price"):
            extra = df["attributes"].map(lambda x: x.get(key) if isinstance(x, dict) else None)
            if key not in df:
                df[key] = extra
            else:
                df[key] = df[key].fillna(extra)
    return df


def show_table(value, preferred=None, *, key=None, height=None):
    if isinstance(value,pd.DataFrame) and value.attrs.get("ik_sample"):
        st.caption("Datos de prueba")
    if value is MISSING:
        return
    df=frame(value)
    if preferred:
        cols=[c for c in preferred if c in df]
        if cols: df=df[cols]
    if df.empty:
        st.markdown('<div class="ik-empty">No hay registros en esta vista.</div>',unsafe_allow_html=True)
        return
    total=len(df)
    df=df.head(1000)
    status_colors={"Disponible":("#dff2e9","#12654f"),"Stock bajo":("#fff0d6","#85550c"),"Sin stock":("#fce5e5","#a72f36"),"Inactivo":("#e8eef3","#52677b"),"Sin mínimo":("#e8eef3","#52677b"),"Desconocido":("#e8eef3","#52677b")}
    money={"unit_cost","unit_price","inventory_value","revenue"}
    numeric_fields=money|{"stock","minimum_stock","quantity","units_sold","sales_count","movement_count","stock_effect","units","restock_quantity","reorder_point","lead_time_days","turnover","average_stock","daily_demand","cumulative_percentage","rank"}
    def cell(field,v):
        if isinstance(v,(dict,list,tuple)): return escape(json.dumps(v,ensure_ascii=False,default=str))
        if pd.isna(v): return '—'
        if field=="Estado":
            bg,fg=status_colors.get(str(v),("#e8eef3","#52677b"))
            return f'<span class="ik-pill" style="background:{bg};color:{fg}">{escape(str(v))}</span>'
        if field=="type":
            color={"STOCK_RECEIVED":"#17695d","STOCK_REMOVED":"#365e87","STOCK_ADJUSTED_IN":"#8c5d1c","STOCK_ADJUSTED_OUT":"#8c5d1c"}.get(str(v),"#536c80")
            return f'<span class="ik-event" style="color:{color}"><i aria-hidden="true"></i>{escape(MOVEMENT_LABELS.get(v,str(v)))}</span>' 
        if field=="reason": return escape({"purchase":"Compra","sale":"Venta","loss":"Pérdida","return":"Devolución","other":"Otro"}.get(v,str(v)))
        if field in ("timestamp","period","date"):
            try:
                return pd.to_datetime(v,utc=True).strftime("%d/%m/%Y %H:%M" if field=="timestamp" else "%d/%m/%Y")
            except (ValueError,TypeError): pass
        if field in money:
            try: return '$ '+f'{float(v):,.2f}'.translate(str.maketrans({',':'.','.':','}))
            except (ValueError,TypeError): pass
        if field in {"turnover","average_stock","daily_demand","cumulative_percentage"}:
            try: return f'{float(v):.2f}'.replace('.',',')+(' ×' if field=="turnover" else '')
            except (ValueError,TypeError): pass
        return escape(str(v))
    def cell_class(c):
        return "ik-num" if c in numeric_fields else "ik-date" if c in {"timestamp","period","date"} else "ik-code" if c in {"id","product_id"} else ""
    headers=''.join(f'<th class="{cell_class(c)}">{escape(str(NAMES.get(c,c)))}</th>' for c in df.columns)
    body=''.join('<tr>'+''.join(f'<td class="{cell_class(c)}">{cell(c,v)}</td>' for c,v in zip(df.columns,row))+'</tr>' for row in df.itertuples(index=False,name=None))
    maxheight=height or min(440,48+44*len(df))
    st.markdown(f'<div class="ik-table-wrap" style="max-height:{maxheight}px"><table class="ik-table"><thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table></div>',unsafe_allow_html=True)
    if total>len(df): st.caption(f"Vista de los primeros {len(df)} de {total} registros. Acotá la consulta para ver el resto.")


def safe(fn, *args, allow_none=False, quiet=False, **kwargs):
    try:
        result=fn(*args,**kwargs)
        if result is None and not allow_none:
            raise NotImplementedError("La operación no devolvió un resultado")
        return result
    except Exception as error:
        LOG.warning("%s: %s",getattr(fn,"__name__",type(fn).__name__),error,exc_info=True)
        if not quiet:
            if isinstance(error,NotImplementedError): st.info("Esta operación todavía no está disponible en InventoryKit.")
            elif isinstance(error,(ValueError,LookupError)): st.warning(str(error))
            else: st.warning("No se pudo completar la operación con InventoryKit. El detalle quedó en la terminal.")
        return MISSING


def unavailable(error):
    message=str(error).lower()
    return (isinstance(error,NotImplementedError) or
            isinstance(error,sqlite3.OperationalError) and "no such column" in message or
            isinstance(error,AttributeError) and any(x in message for x in ("_data", "attribute 'find'", "attribute 'find_events'")) or
            isinstance(error,TypeError) and "nonetype" in message or
            isinstance(error,RuntimeError) and any(t in message for t in ("no se pudieron obtener", "no hay una instancia", "pendiente", "no disponible")))

def numeric(value, currency=False):
    if value is MISSING or value is None or pd.isna(value):
        return "—"
    formatted = f"{value:,.0f}".replace(",", ".")
    return ("$ " if currency else "") + formatted


def kpi(label,value,note="",accent=BLUE):
    icons={"Productos activos":"<path d='M4 7l8-4 8 4v10l-8 4-8-4z M4 7l8 4 8-4 M12 11v10' />","Valor del inventario":"<path d='M3 7h18v13H3z M7 7V4h10v3 M15 13h3' />","Unidades en stock":"<path d='M4 5h16v15H4z M4 10h16 M4 15h16' />","Bajo el mínimo":"<path d='M12 3l10 18H2z M12 9v5 M12 17v1' />"}
    icon=icons.get(label,"<path d='M4 18V9 M10 18V4 M16 18v-6 M22 18H2' />")
    st.markdown(f'<div class="ik-kpi" style="--ik-accent:{accent}"><svg class="ik-kpi-art" viewBox="0 0 112 80" aria-hidden="true" fill="none" stroke="currentColor"><path d="M2 79 C25 35 55 60 77 27 S103 9 116 -3"/><path d="M15 83 C38 39 64 65 86 34 S109 19 121 9"/><path d="M30 85 C50 49 74 72 95 43 S112 30 125 22"/></svg><div class="ik-kpi-top"><div class="ik-kpi-label">{escape(label)}</div><div class="ik-kpi-icon"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="{accent}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{icon}</svg></div></div><div class="ik-kpi-value">{escape(str(value))}</div><div class="ik-kpi-note">{escape(note)}</div></div>',unsafe_allow_html=True)


def hero_art(page):
    # Decorative contour geometry: not a representation of the data.
    profile = {
        "Resumen": (82, 5), "Productos": (110, -3), "Movimientos": (58, 9),
        "Ajustes y alertas": (95, 3), "Historial": (73, 8), "Consultas avanzadas": (112, 1),
        "Ventas y demanda": (48, 10), "Stock y rotación": (85, -2), "Valor y ABC": (65, 6),
        "Reposición": (90, 7), "Fuentes de datos": (108, -4),
    }
    bend, spread = profile.get(page, (80, 5))
    paths = []
    for i in range(13):
        d = f"M{65+i*10} 166 C{133+i*9} {bend+i*spread} {211+i*10} {147-i*5} {285+i*9} {55-i*5} S{402+i*5} {12+i*5} 520 {18+i*11}"
        paths.append(f'<path d="{d}" stroke="{("#d0edf0" if i%4==0 else "#b2d4e3")}" stroke-width="{(1.35 if i%4==0 else .8)}" opacity="{(.39 if i%4==0 else .20)}"/>')
    return ('<svg class="ik-hero-art" viewBox="0 0 500 160" preserveAspectRatio="xMaxYMid slice" aria-hidden="true" fill="none">'
            '<path d="M75 175 C172 89 206 155 296 65 S425 31 530 -20" stroke="#b5dfe2" stroke-width="32" opacity=".075" stroke-linecap="round"/>'
            + ''.join(paths) + '</svg>')


def hero(page,description,demo):
    group=next((g.title() for g,pages in PAGES.items() if page in pages),"Inventario")
    tag='<span class="ik-tag ik-demo"><i class="ik-dot"></i> DEMOSTRACIÓN</span>' if demo else '<span class="ik-tag"><i class="ik-dot"></i> INVENTARIO REAL</span>'
    eyebrow=f'Ferretería &nbsp; / &nbsp; {escape(group)} &nbsp; / &nbsp; {escape(page)}'
    st.markdown(f'<div class="ik-topline"><span>{eyebrow}</span>{tag}</div><div class="ik-hero" data-module="{escape(page)}"><h1>{escape(page)}</h1><p>{escape(description)}</p>{hero_art(page)}</div>',unsafe_allow_html=True)

def tint(color, fraction):
    """Lighten a presentation color without changing the data encoding."""
    rgb = [int(color[i:i+2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(v+(255-v)*fraction):02x}" for v in rgb)


def render_vega(data,spec):
    # Distinct widget IDs even when two charts have identical specs and data.
    n=st.session_state.get("ik_chart_index",0)
    st.session_state.ik_chart_index=n+1
    kwargs=dict(use_container_width=True,theme=None)
    try:
        if "key" in inspect.signature(st.vega_lite_chart).parameters:
            kwargs["key"]=f"ik_chart_{st.session_state.get('ik_nav','page')}_{n}"
        else:
            spec=deepcopy(spec);spec["usermeta"]={"inventorykit_chart":f"{st.session_state.get('ik_nav','page')}_{n}"}
        st.vega_lite_chart(data,spec,**kwargs)
    except Exception as error:
        LOG.warning("Gráfico no disponible: %s",error,exc_info=True)
        st.caption("Visualización no disponible; se conserva el detalle de los datos.")
        show_table(data)


def chart(df,x,y,kind="bar",color=BLUE,x_label=None,y_label=None,height=242):
    if isinstance(df,pd.DataFrame) and df.attrs.get("ik_sample"):
        st.caption("Datos de prueba")
    if not isinstance(df,pd.DataFrame) or df.empty or x not in df or y not in df:
        st.markdown('<div class="ik-empty">Sin datos suficientes para este gráfico.</div>',unsafe_allow_html=True); return
    plot=df[[x,y]].copy()
    if x=="type": plot[x]=plot[x].map(lambda v:MOVEMENT_LABELS.get(v,v))
    plot[y]=pd.to_numeric(plot[y],errors="coerce"); plot=plot.dropna(subset=[x,y])
    temporal=x in ("period","timestamp","date")
    if temporal:
        plot[x]=pd.to_datetime(plot[x],utc=True,errors="coerce",format="mixed")
        plot=plot.dropna(subset=[x]).sort_values(x)
    if plot.empty: st.caption("Sin valores numéricos disponibles."); return
    xlabel=x_label or NAMES.get(x,x); ylabel=y_label or NAMES.get(y,y)
    ax={
        "labelColor":"#486377","titleColor":"#3f5c72","gridColor":"#e2eaf0","gridOpacity":0.76,"gridDash":[3,5],
        "labelFontSize":13,"titleFontSize":13,"domain":False,"ticks":False,
        "labelPadding":10,"titlePadding":14,"labelLimit":220
    }
    tip=[{"field":x,"type":"temporal" if temporal else "nominal","title":xlabel,**({"format":"%d/%m/%Y"} if temporal else {})},{"field":y,"type":"quantitative","title":ylabel,"format":",.2f"}]
    spec={
        "background":"#ffffff","padding":{"top":12,"left":8,"right":10,"bottom":12},"height":height,
        "config":{"background":"#ffffff","view":{"stroke":None},"axis":ax,"font":"Segoe UI",
                  "legend":{"labelColor":"#476175","labelFontSize":13,"titleColor":"#476175"}}
    }
    if kind=="line":
        enc={
            "x":{"field":x,"type":"temporal" if temporal else "ordinal","title":None,
                 "axis":{"format":"%d/%m","labelAngle":0,"tickCount":6,"grid":False,"labelOverlap":"greedy"} if temporal else {"labelAngle":0,"grid":False}},
            "y":{"field":y,"type":"quantitative","title":ylabel,"scale":{"zero":True},"axis":{"tickCount":4,"grid":True}},
            "tooltip":tip
        }
        curve="step-after" if y=="stock" else "monotone"
        spec["layer"]= [
            {"mark":{"type":"area","color":{"gradient":"linear","x1":0,"y1":0,"x2":0,"y2":1,
                        "stops":[{"offset":0,"color":color},{"offset":1,"color":"#ffffff"}]},
                     "opacity":0.23,"interpolate":curve},"encoding":enc},
            {"mark":{"type":"line","color":color,"strokeWidth":3.0,"interpolate":curve,
                     "strokeCap":"round","strokeJoin":"round"},"encoding":enc},
            {"mark":{"type":"point","filled":True,"size":38 if len(plot)<=14 else 70,"opacity":0.9 if len(plot)<=14 and y!="stock" else 0,"color":color,
                     "stroke":"#ffffff","strokeWidth":1.6},"encoding":enc}
        ]
    elif kind=="donut":
        plot=plot[plot[y]>0]
        if plot.empty: st.caption("No hay cantidades positivas para distribuir."); return
        domain=["Disponible","Stock bajo","Sin stock","Sin mínimo","Desconocido","Inactivo"] if x=="Estado" else ["A","B","C"] if x=="abc_class" else plot[x].unique().tolist()
        palette=[TEAL,AMBER,"#d06a6a","#95a6b7","#6d7f90","#cbd7e1"] if x=="Estado" else [BLUE,TEAL,AMBER] if x=="abc_class" else [TEAL,AMBER,BLUE,"#94a3b8"]
        spec["layer"] = [
            {"mark":{"type":"arc","innerRadius":65,"outerRadius":97,"cornerRadius":5,"padAngle":0.045},"encoding":{
                "theta":{"field":y,"type":"quantitative"},
                "color":{"field":x,"type":"nominal","scale":{"domain":domain,"range":palette},"legend":None},
                "tooltip":tip}},
            {"mark":{"type":"text","align":"center","baseline":"middle","dy":-7,"fontSize":20 if y=="revenue" else 26,"fontWeight":"bold","color":NAVY},
             "encoding":{"text":{"aggregate":"sum","field":y,"type":"quantitative","format":"$,.0f" if y=="revenue" else ",.0f"}}},
            {"transform":[{"aggregate":[{"op":"sum","field":y,"as":"_ik_total"}]}],
             "mark":{"type":"text","align":"center","baseline":"middle","dy":17,"fontSize":12,"color":"#4c6478"},
             "encoding":{"text":{"value":"Ingresos" if y=="revenue" else "Productos" if x=="Estado" else "Total"}}}
        ]
    elif not temporal:
        plot=plot.sort_values(y,ascending=False).head(12)
        spec["height"]=max(height, min(408, 33*len(plot)+34))
        spec.update(mark={"type":"bar","color":{"gradient":"linear","x1":0,"y1":0,"x2":1,"y2":0,"stops":[{"offset":0,"color":color},{"offset":1,"color":tint(color,.25)}]},"cornerRadiusEnd":8,"size":18},encoding={
            "tooltip":tip,
            "y":{"field":x,"type":"nominal","title":None,"sort":"-x","axis":{"grid":False,"labelLimit":230}},
            "x":{"field":y,"type":"quantitative","title":ylabel,"scale":{"zero":True},"axis":{"grid":True,"tickCount":4}}
        })
    else:
        plot["_period_label"]=plot[x].dt.strftime("%d/%m/%Y")
        spec.update(mark={"type":"bar","color":{"gradient":"linear","x1":0,"y1":1,"x2":0,"y2":0,"stops":[{"offset":0,"color":color},{"offset":1,"color":tint(color,.25)}]},"cornerRadiusEnd":6},encoding={
            "tooltip":tip,
            "x":{"field":"_period_label","type":"nominal","title":None,"sort":plot["_period_label"].tolist(),"axis":{"labelAngle":0,"grid":False,"labelOverlap":"greedy"}},
            "y":{"field":y,"type":"quantitative","title":ylabel,"axis":{"tickCount":4,"grid":True}}
        })
    render_vega(plot,spec)
    if kind=="donut":
        cmap=dict(zip(domain,palette)); total=plot[y].sum()
        legend=''.join(f'<span><i style="background:{cmap.get(v,BLUE)}"></i>{escape(str(v))} <b>{float(n)/total:.0%}</b></span>' for v,n in zip(plot[x],plot[y]))
        st.markdown(f'<div class="ik-legend">{legend}</div>',unsafe_allow_html=True)


def heading(title,subtitle=""):
    st.markdown(f'<div class="ik-section">{escape(title)}</div><div class="ik-sub">{escape(subtitle)}</div>',unsafe_allow_html=True)


def catalog_view(p, demo=False):
    p=p.copy()
    if "stock" in p:
        stock=pd.to_numeric(p.stock,errors="coerce")
        minimum=pd.to_numeric(p.get("minimum_stock",pd.Series(index=p.index,dtype=float)),errors="coerce")
        active=p.get("active",pd.Series(True,index=p.index)).fillna(False).astype(bool)
        p["Estado"]=["Inactivo" if not a else "Desconocido" if pd.isna(q) else "Sin stock" if q==0 else "Sin mínimo" if pd.isna(m) else "Stock bajo" if q<m else "Disponible" for q,m,a in zip(stock,minimum,active)]
        if demo and "unit_cost" in p: p["inventory_value"]=stock*pd.to_numeric(p.unit_cost,errors="coerce")
    return p


def navigate(page):
    st.session_state.ik_nav=page
    st.session_state.ik_scroll_top=True
    st.session_state.pop("ik_query_result",None)
    st.rerun()


class DemoInventory:
    def __init__(self):
        self.products = {}
        self.events = []
        self.today = pd.Timestamp(date.today(), tz="UTC")
        rng = random.Random(23)
        catalog = [
            ("H001", "Taladro percutor", "Herramientas eléctricas", 2840, 7, 6, 18),
            ("H002", "Amoladora angular", "Herramientas eléctricas", 1950, 5, 7, 12),
            ("H003", "Martillo de carpintero", "Herramientas manuales", 430, 12, 4, 60),
            ("H004", "Juego de llaves", "Herramientas manuales", 780, 10, 5, 30),
            ("H005", "Destornillador Phillips", "Herramientas manuales", 165, 18, 3, 90),
            ("F001", "Tornillos 4 × 40 (caja)", "Fijaciones", 190, 22, 3, 110),
            ("F002", "Tacos de nylon (bolsa)", "Fijaciones", 90, 25, 3, 140),
            ("F003", "Clavos 2 pulgadas (kg)", "Fijaciones", 135, 15, 4, 65),
            ("P001", "Pintura látex 4 L", "Pintura", 820, 10, 5, 35),
            ("P002", "Rodillo de pintura", "Pintura", 210, 12, 4, 52),
            ("S001", "Guantes de trabajo", "Seguridad", 155, 20, 4, 72),
            ("S002", "Lentes de protección", "Seguridad", 245, 15, 6, 16),
            ("H006", "Pinza universal", "Herramientas manuales", 410, 8, 5, 52),
            ("H007", "Sierra circular", "Herramientas eléctricas", 4150, 3, 8, 15),
            ("H008", "Cinta métrica 5 m", "Herramientas manuales", 210, 12, 4, 80),
            ("H009", "Mechas HSS 8 mm", "Accesorios", 135, 18, 3, 90),
            ("H010", "Disco de corte 115 mm", "Accesorios", 105, 25, 3, 120),
            ("F004", "Arandelas M8 (caja)", "Fijaciones", 120, 15, 4, 80),
            ("F005", "Tuercas M8 (caja)", "Fijaciones", 145, 10, 4, 75),
            ("P003", "Pincel 2 pulgadas", "Pintura", 160, 12, 4, 70),
            ("P004", "Sellador acrílico", "Pintura", 335, 8, 5, 45),
            ("S003", "Protector auditivo", "Seguridad", 460, 6, 7, 22),
            ("E001", "Cable 2,5 mm (rollo)", "Electricidad", 1680, 5, 6, 24),
            ("E002", "Cinta aisladora", "Electricidad", 65, 20, 3, 110),
            ("E003", "Interruptor unipolar", "Electricidad", 180, 10, 4, 62),
            ("E004", "Multímetro digital", "Electricidad", 980, 4, 8, 15),
        ]
        for pid, name, category, cost, minimum, lead, initial in catalog:
            self.products[pid] = dict(id=pid, name=name, category=category, description="", active=True, attributes={"unit_cost":cost,"minimum_stock":minimum,"lead_time_days":lead})
            self._event(pid, "PRODUCT_CREATED", 0, self.today - pd.Timedelta(days=121))
            self._event(pid, "STOCK_RECEIVED", initial, self.today - pd.Timedelta(days=120), {"reason":"purchase","unit_cost":cost})
        for day in range(100, 0, -1):
            when = self.today - pd.Timedelta(days=day)
            for pid in rng.sample([pid for pid in self.products if pid not in ("S002","E004")], rng.randint(5, 10)):
                cost = self.products[pid]["attributes"]["unit_cost"]
                stock = self.stock(pid)
                if stock < 8 and pid not in ("H002", "H007"):
                    self._event(pid, "STOCK_RECEIVED", rng.randint(20, 75), when + pd.Timedelta(hours=8), {"reason":"purchase","unit_cost":cost})
                amount = min(self.stock(pid), rng.randint(1, 4))
                if amount:
                    self._event(pid, "STOCK_REMOVED", amount, when + pd.Timedelta(hours=14), {"reason":"sale","unit_price":round(cost*1.45,2),"unit_cost":cost})
        self._event("P002", "STOCK_ADJUSTED_OUT", min(2, self.stock("P002")), self.today - pd.Timedelta(hours=5)) if self.stock("P002") else None

    def _event(self, pid, kind, quantity, when=None, attrs=None):
        event = dict(id=len(self.events)+1, product_id=pid, type=kind, quantity=quantity, timestamp=str(when if when is not None else pd.Timestamp.now(tz="UTC")), attributes=dict(attrs or {}))
        self.events.append(event)
        return deepcopy(event)

    def _active(self, pid):
        if pid not in self.products or not self.products[pid]["active"]:
            raise ValueError("El producto no existe o está desactivado.")
        return self.products[pid]

    def stock(self, pid):
        if pid not in self.products:
            raise ValueError("El producto no existe.")
        return sum(SIGNS.get(e["type"],0)*e["quantity"] for e in self.events if e["product_id"]==pid)

    def catalog(self, include_inactive=False):
        return [dict(deepcopy(p), stock=self.stock(pid)) for pid,p in self.products.items() if p["active"] or include_inactive]

    def get_one(self, pid):
        return dict(deepcopy(self._active(pid)), stock=self.stock(pid))

    def add_one(self, pid, name, *, category=None, description=None, attributes=None):
        if not pid.strip() or not name.strip() or pid in self.products:
            raise ValueError("Código y nombre obligatorios; el código no puede repetirse.")
        self.products[pid] = dict(id=pid,name=name,category=category,description=description,attributes=deepcopy(attributes or {}),active=True)
        self._event(pid,"PRODUCT_CREATED",0)
        return self.get_one(pid)

    def update(self, pid, changes):
        product = self._active(pid)
        new = deepcopy(product)
        for key,value in changes.items():
            if key.startswith("attributes."):
                new["attributes"][key.split(".",1)[1]] = value
            elif key in ("name","category","description"):
                new[key]=value
            else:
                raise ValueError(f"Campo no editable: {key}")
        if not isinstance(new["name"],str) or not new["name"].strip():
            raise ValueError("Nombre obligatorio.")
        self.products[pid] = new
        return 1

    def delete_one(self,pid):
        product = self._active(pid)
        if self.stock(pid):
            raise ValueError("El stock debe ser cero para desactivar el producto.")
        product["active"]=False
        return self._event(pid,"PRODUCT_DELETED",0)

    def receive_one(self,pid,quantity,*,attributes=None):
        self._active(pid)
        if type(quantity) is not int or quantity<=0:
            raise ValueError("La cantidad debe ser positiva.")
        return self._event(pid,"STOCK_RECEIVED",quantity,attrs=attributes)

    def remove_one(self,pid,quantity,*,attributes=None):
        self._active(pid)
        if type(quantity) is not int or quantity<=0 or quantity>self.stock(pid):
            raise ValueError("Cantidad inválida o stock insuficiente.")
        return self._event(pid,"STOCK_REMOVED",quantity,attrs=attributes)

    def adjust_stock(self,pid,actual):
        self._active(pid)
        if type(actual) is not int or actual<0:
            raise ValueError("Conteo inválido.")
        diff=actual-self.stock(pid)
        return self._event(pid,"STOCK_ADJUSTED_IN" if diff>0 else "STOCK_ADJUSTED_OUT",abs(diff)) if diff else None

    def set_minimum_stock(self,pid,quantity):
        if type(quantity) is not int or quantity<0:
            raise ValueError("Mínimo inválido.")
        self._active(pid)["attributes"]["minimum_stock"]=quantity
        return self.get_one(pid)

    def history(self,pid):
        if pid not in self.products:
            raise ValueError("El producto no existe.")
        return [deepcopy(e) for e in self.events if e["product_id"]==pid]

    def stock_at(self,pid,timestamp):
        cutoff=pd.to_datetime(timestamp,utc=True)
        return sum(SIGNS.get(e["type"],0)*e["quantity"] for e in self.history(pid) if pd.to_datetime(e["timestamp"],utc=True)<=cutoff)

    def batch(self, action, values):
        old=(deepcopy(self.products),deepcopy(self.events))
        try:
            out=[]
            for v in values:
                if action=="add_many":
                    params=dict(v); pid=params.pop("id"); name=params.pop("name")
                    out.append(self.add_one(pid,name,**params))
                elif action in ("receive_many","remove_many"):
                    params=dict(v); pid=params.pop("id"); amount=params.pop("quantity")
                    out.append(getattr(self,action.replace("many","one"))(pid,amount,**params))
                else:
                    out.append(getattr(self,action.replace("many","one"))(v))
            return out
        except Exception:
            self.products,self.events=old
            raise


class DemoSession:
    """Synthetic historical scenario; validate supported writes with the public library in memory."""
    schema_version=2
    def __init__(self):
        self.model=DemoInventory()
        self.last_verified=False

    def __getattr__(self,name):
        if name.startswith("__") or name=="model": raise AttributeError(name)
        return getattr(object.__getattribute__(self,"model"),name)

    @staticmethod
    def _record(value):
        if isinstance(value,dict): return value
        return vars(value)

    def _seed(self,inv):
        for row in self.model.catalog(True):
            inv.add_one(row["id"],row["name"],category=row.get("category"),description=row.get("description"),attributes=deepcopy(row.get("attributes",{})))
            if row["stock"]>0: inv.receive_one(row["id"],int(row["stock"]))
            if not row["active"]: inv.delete_one(row["id"])

    def _verify(self,inv,expected,ids):
        from inventorykit import ProductNotFoundError
        for pid in ids:
            row=expected.products[pid]
            if not row["active"]:
                try: inv.get_one(pid)
                except ProductNotFoundError: continue
                raise RuntimeError("La baja no fue confirmada por la biblioteca")
            real=self._record(inv.get_one(pid))
            for field in ("id","name","category","description","attributes"):
                if real.get(field)!=row.get(field): raise RuntimeError(f"Diferencia en {field}")
            if inv.stock(pid)!=expected.stock(pid): raise RuntimeError("El saldo no coincide")

    def _write(self,method,*args,**kwargs):
        candidate=deepcopy(self.model)
        result=getattr(candidate,method)(*args,**kwargs)
        self.last_verified=False
        try:
            from inventorykit import Inventory,Filter
            with Inventory(":memory:") as inv:
                self._seed(inv)
                if method=="update":
                    real=inv.update_one(Filter({"id":args[0]}),inventory_changes(args[1]))
                elif method=="batch":
                    action,items=args
                    real=getattr(inv,action)(deepcopy(items))
                    if not isinstance(real,list) or len(real)!=len(items): raise NotImplementedError("Lote incompleto")
                else:
                    fn=getattr(inv,method)
                    call_kwargs=deepcopy(kwargs)
                    if method in ("receive_one","remove_one") and "attributes" not in inspect.signature(fn).parameters:
                        if call_kwargs.get("attributes"): raise NotImplementedError("Atributos de eventos pendientes")
                        call_kwargs.pop("attributes",None)
                    real=fn(*args,**call_kwargs)
                changed={pid for pid,row in candidate.products.items() if self.model.products.get(pid)!=row or pid not in self.model.products or self.model.stock(pid)!=candidate.stock(pid)}
                if method=="batch" and args[0]=="get_many": changed=set(args[1])
                self._verify(inv,candidate,changed)
                if method in ("receive_one","remove_one") and kwargs.get("attributes"):
                    if self._record(real).get("attributes")!=kwargs["attributes"]: raise RuntimeError("Atributos de evento no persistidos")
                if method=="batch" and args[0] in ("receive_many","remove_many"):
                    for actual,item in zip(real,args[1]):
                        if item.get("attributes") and self._record(actual).get("attributes")!=item["attributes"]: raise RuntimeError("Atributos de lote no persistidos")
                if method=="update" and real!=1: raise RuntimeError("Actualización no confirmada")
                if method=="batch" and args[0]=="get_many":
                    if [self._record(item).get("id") for item in real]!=list(args[1]): raise RuntimeError("Orden de consulta distinto")
                if method in ("receive_one","remove_one","delete_one") and real is None: raise NotImplementedError("Evento no devuelto")
                if method=="adjust_stock" and result is not None and real is None: raise NotImplementedError("Ajuste no confirmado")
                self.last_verified=True
        except Exception as error:
            LOG.info("Demostración: %s se conserva como simulación: %s",method,error)
        self.model=candidate
        return result

    def add_one(self,pid,name,*,category=None,description=None,attributes=None):
        return self._write("add_one",pid,name,category=category,description=description,attributes=attributes)
    def receive_one(self,pid,quantity,*,attributes=None):
        return self._write("receive_one",pid,quantity,attributes=attributes)
    def remove_one(self,pid,quantity,*,attributes=None):
        return self._write("remove_one",pid,quantity,attributes=attributes)
    def delete_one(self,pid): return self._write("delete_one",pid)
    def adjust_stock(self,pid,actual): return self._write("adjust_stock",pid,actual)
    def set_minimum_stock(self,pid,quantity): return self._write("set_minimum_stock",pid,quantity)
    def update(self,pid,changes): return self._write("update",pid,changes)
    def batch(self,action,values): return self._write("batch",action,values)


class DemoStatistics:
    def __init__(self, inventory):
        self.inventory=inventory
        self.products=flatten(inventory.catalog())
        for column in ("id","name","category","stock","unit_cost","minimum_stock","lead_time_days"):
            if column not in self.products: self.products[column]=pd.Series(index=self.products.index,dtype="object")
        self.events=flatten(inventory.events)
        self.events["timestamp"]=pd.to_datetime(self.events["timestamp"],utc=True,format="mixed")

    def _period(self,start,end):
        a=pd.Timestamp(start,tz="UTC"); b=pd.Timestamp(end,tz="UTC")+pd.Timedelta(days=1)
        if a>=b: raise ValueError("Período inválido.")
        return a,b

    def _sales(self,start,end):
        a,b=self._period(start,end)
        e=self.events
        return e[(e.timestamp>=a)&(e.timestamp<b)&(e.type=="STOCK_REMOVED")&(e.reason=="sale")].copy()

    def _rank(self,start,end,limit,ascending):
        sales=self._sales(start,end)
        g=sales.groupby("product_id",as_index=False).agg(units_sold=("quantity","sum"),sales_count=("quantity","size"))
        p=self.products[["id","name","category"]].rename(columns={"id":"product_id"})
        out=p.merge(g,on="product_id",how="left")
        out[["units_sold","sales_count"]]=out[["units_sold","sales_count"]].fillna(0).astype(int)
        return out.sort_values(["units_sold","product_id"],ascending=[ascending,True]).head(limit)

    def top_products(self,start,end,limit=10):
        out=self._rank(start,end,limit,False)
        return out[out.units_sold>0]
    def least_sold_products(self,start,end,limit=10): return self._rank(start,end,limit,True)

    def sales_by_period(self,start,end,frequency="D"):
        a,b=self._period(start,end)
        sales=self._sales(start,end)
        labels=sales.timestamp.dt.tz_localize(None).dt.to_period(frequency).dt.start_time
        g=sales.assign(period=labels).groupby("period").agg(units_sold=("quantity","sum"),sales_count=("quantity","size"))
        periods=pd.period_range(a.tz_localize(None),b.tz_localize(None)-pd.Timedelta(microseconds=1),freq=frequency).start_time
        out=g.reindex(periods,fill_value=0).rename_axis("period").reset_index()
        return out

    def peak_periods(self,start,end,frequency="D"):
        d=self.sales_by_period(start,end,frequency)
        return d[d.units_sold>0].sort_values(["units_sold","period"],ascending=[False,True]).head(5)

    def movement_summary(self,start,end):
        a,b=self._period(start,end); e=self.events
        e=e[(e.timestamp>=a)&(e.timestamp<b)]
        return pd.DataFrame([dict(type=t,units=int(e.loc[e.type==t,"quantity"].sum()),movement_count=int((e.type==t).sum()),stock_effect=sign*int(e.loc[e.type==t,"quantity"].sum())) for t,sign in SIGNS.items()])

    def stock_evolution(self,start,end):
        a,b=self._period(start,end)
        dates=pd.date_range(a,b-pd.Timedelta(days=1),freq="D")
        e=self.events.copy(); e["effect"]=e.quantity*e.type.map(SIGNS).fillna(0)
        rows=[]
        for pid in self.products.id:
            subset=e[e.product_id==pid]
            initial=subset.loc[subset.timestamp<a,"effect"].sum()
            daily=subset[(subset.timestamp>=a)&(subset.timestamp<b)].groupby(subset.timestamp.dt.floor("D")).effect.sum()
            vals=daily.reindex(dates,fill_value=0).cumsum()+initial
            rows.extend(dict(product_id=pid,timestamp=d,stock=int(v)) for d,v in vals.items())
        return pd.DataFrame(rows,columns=["product_id","timestamp","stock"])

    def stock_turnover(self,start,end):
        avg=self.stock_evolution(start,end).groupby("product_id",as_index=False).stock.mean().rename(columns={"stock":"average_stock"})
        rank=self._rank(start,end,len(self.products),False)
        out=rank.merge(avg,on="product_id",how="left")
        out["turnover"]=(out.units_sold/out.average_stock.where(out.average_stock>0)).round(2)
        return out

    def dead_stock(self,days):
        end=date.today(); start=end-timedelta(days=days-1)
        sold=self._rank(str(start),str(end),len(self.products),True)
        p=self.products.rename(columns={"id":"product_id"})
        out=p.merge(sold[["product_id","units_sold"]],on="product_id",how="left")
        return out[(out.stock>0)&(out.units_sold==0)][["product_id","name","stock","units_sold"]]

    def inventory_value(self):
        p=self.products.rename(columns={"id":"product_id"}).copy()
        p["inventory_value"]=p.stock*pd.to_numeric(p.unit_cost,errors="coerce")
        return p[["product_id","name","stock","unit_cost","inventory_value"]].sort_values("inventory_value",ascending=False)

    def abc_analysis(self,start,end,a_threshold=.8,b_threshold=.95):
        sales=self._sales(start,end)
        prices=pd.to_numeric(sales.get("unit_price",pd.Series(index=sales.index,dtype=float)),errors="coerce")
        if prices.isna().any(): raise ValueError("Hay ventas sin precio unitario: no se puede calcular una clasificación ABC completa.")
        sales["revenue"]=sales.quantity*prices
        g=sales.groupby("product_id",as_index=False).revenue.sum(min_count=1).sort_values("revenue",ascending=False)
        g=g[g.revenue.notna() & (g.revenue>0)].copy()
        if g.empty: return pd.DataFrame(columns=["product_id","name","revenue","cumulative_percentage","abc_class"])
        share=g.revenue/g.revenue.sum(); previous=share.cumsum()-share
        g["cumulative_percentage"]=(share.cumsum()*100).round(2)
        g["abc_class"]=previous.map(lambda v:"A" if v<a_threshold else "B" if v<b_threshold else "C")
        return g.merge(self.products[["id","name"]],left_on="product_id",right_on="id",how="left").drop(columns="id")

    def minimum_stock(self,start,end,safety_days=0):
        a,b=self._period(start,end)
        rank=self._rank(start,end,len(self.products),False)
        p=self.products.rename(columns={"id":"product_id"})
        d=rank.merge(p[["product_id","stock","lead_time_days"]],on="product_id",how="left")
        d["daily_demand"]=d.units_sold/(b-a).days
        d["reorder_point"]=(d.daily_demand*(pd.to_numeric(d.lead_time_days,errors="coerce")+safety_days)).map(lambda n:math.ceil(n) if pd.notna(n) else None)
        return d

    def restock_recommendations(self,start,end,coverage_days,safety_days=0):
        d=self.minimum_stock(start,end,safety_days)
        target=d.daily_demand*(coverage_days+safety_days)
        d["restock_quantity"]=(target-d.stock).map(lambda n:max(0,math.ceil(n)) if pd.notna(n) else None)
        return d.sort_values("restock_quantity",ascending=False)


def inventory_changes(changes):
    fields={}
    attributes={}
    for key,value in changes.items():
        if key in ("name","category","description"):
            fields[key]=value
        elif key.startswith("attributes.") and key.split(".",1)[1]:
            attributes[key.split(".",1)[1]]=value
        else:
            raise ValueError(f"Campo no editable: {key}")
    if attributes: fields["$set"]=attributes
    return fields

class Backend:
    def __init__(self, inventory, demo, *, sample_allowed=True):
        self.inventory=inventory
        self.demo=demo
        self.sample_allowed=sample_allowed
        self._notices=set()
        self._product_cache={}
        self._event_cache=None
        self.partial_events=False
        self.active_only=False

    def notice(self,message):
        if message not in self._notices:
            self._notices.add(message)
            LOG.info(message)

    def products(self,include_inactive=False):
        if self.demo: return self.inventory.catalog(include_inactive)
        if include_inactive in self._product_cache: return deepcopy(self._product_cache[include_inactive])
        try:
            rows=self.inventory.find(include_inactive=include_inactive)
            if not isinstance(rows,list): raise NotImplementedError("find() no devolvió una lista")
            # The current storage ignores include_inactive; do not claim the list includes inactive records.
            if include_inactive and not any(isinstance(r,dict) and r.get("active") in (False,0) for r in rows):
                self.notice("El motor puede omitir productos inactivos; la vista solo confirma los registros devueltos.")
            if any(not isinstance(row,dict) or "id" not in row or "stock" not in row for row in rows): raise NotImplementedError("Contrato de catálogo incompleto")
            result=flatten(rows).to_dict("records")
        except Exception as exc:
            if not unavailable(exc) or not callable(getattr(self.inventory,"list_products",None)): raise
            # Public v1 API is available in the current repo. No direct SQL, no sample rows.
            self.active_only=True
            products=self.inventory.list_products()
            if not isinstance(products,list): raise RuntimeError("El catálogo alternativo tampoco devolvió una lista") from exc
            result=[]
            for product in products:
                row=dict(product) if isinstance(product,dict) else vars(product).copy()
                row["active"]=True
                row["stock"]=self.inventory.stock(row["id"])
                result.append(row)
            self.notice("Catálogo SQLite real mediante list_products() y stock(); find() pendiente. Solo referencias activas." if include_inactive else "Catálogo SQLite real mediante la API compatible (list_products y stock).")
        self._product_cache[include_inactive]=deepcopy(result)
        return result

    def events(self,limit=None):
        if self.demo:
            return sorted(self.inventory.events,key=lambda e:(e["timestamp"],e["id"]),reverse=True)[:limit]
        if self._event_cache is not None: return deepcopy(self._event_cache[:limit])
        from inventorykit import Sort
        try:
            rows=self.inventory.find_events(sort=Sort({"id":-1}))
            if not isinstance(rows,list) or any(not isinstance(row,dict) or not {"id","product_id","type","quantity","timestamp"}.issubset(row) for row in rows): raise NotImplementedError("Contrato de eventos incompleto")
            self._event_cache=deepcopy(rows)
            return rows[:limit]
        except Exception as error:
            if not unavailable(error): raise
            self.partial_events=True
            # history is public and works independently of the unfinished global event query.
            rows=[]
            for product in self.products():
                history=self.inventory.history(product["id"])
                if not isinstance(history,list): raise RuntimeError("history() no devolvió una lista")
                rows.extend(dict(e) if isinstance(e,dict) else vars(e).copy() for e in history)
            rows.sort(key=lambda e:(str(e.get("timestamp","")),e.get("id",0)),reverse=True)
            self.notice("Actividad real recuperada con history(); no incluye productos desactivados mientras find_events esté pendiente.")
            self._event_cache=deepcopy(rows)
            return rows[:limit]

    def update(self,pid,changes):
        if self.demo: return self.inventory.update(pid,changes)
        from inventorykit import Filter
        result=self.inventory.update_one(Filter({"id":pid}),inventory_changes(changes))
        self._product_cache.clear(); self._event_cache=None
        return result

    def movement(self,kind,pid,qty,attrs):
        fn=self.inventory.receive_one if kind=="Entrada" else self.inventory.remove_one
        if "attributes" in inspect.signature(fn).parameters:
            return fn(pid,qty,attributes=attrs)
        if attrs: raise NotImplementedError("El motor aún no admite atributos de movimientos. Elegí sin motivo ni precio para registrar un movimiento básico.")
        return fn(pid,qty)

    def batch(self,action,values):
        return self.inventory.batch(action,values) if self.demo else getattr(self.inventory,action)(values)

    def statistics(self,data=None):
        if self.demo: return DemoStatistics(self.inventory)
        from inventorykit import InventoryData, InventoryStatistics
        source=InventoryData.from_inventory(self.inventory) if data is None else data
        if source is None: raise NotImplementedError("InventoryData aún no devuelve una fuente de datos.")
        if method_pending(InventoryStatistics,"__init__"): raise NotImplementedError("Inicialización de estadísticas pendiente")
        return InventoryStatistics(source)


class HybridStatistics:
    """Real calls first. Only failed/unimplemented results may use a clearly labelled, isolated sample."""
    def __init__(self,backend,external=None):
        self.backend=backend
        self.external=external
        self.real=None
        self.sample=None
        self.init_error=None
        try: self.real=backend.statistics(external)
        except Exception as error: self.init_error=error

    def __getattr__(self,name):
        if name.startswith("_"): raise AttributeError(name)
        def run(*args):
            try:
                if self.real is None: raise self.init_error or NotImplementedError("Motor estadístico no disponible")
                if method_pending(type(self.real),name): raise NotImplementedError(f"{name} pendiente")
                result=getattr(self.real,name)(*args)
                if not isinstance(result,pd.DataFrame): raise NotImplementedError("El método no devuelve un DataFrame")
                return result
            except Exception as exc:
                if self.external is not None or not self.backend.sample_allowed or not unavailable(exc): raise
                LOG.info("Análisis de muestra %s: %s",name,exc)
                if self.sample is None: self.sample=DemoStatistics(demo_backend().inventory)
                result=getattr(self.sample,name)(*args)
                result.attrs["ik_sample"]=True
                result.attrs["ik_error"]=f"{type(exc).__name__}: {exc}"
                return result
        return run


def is_sample(result):
    return isinstance(result,pd.DataFrame) and result.attrs.get("ik_sample",False)


def date_range(key):
    a,b=st.columns(2)
    start=a.date_input("Desde",value=date.today()-timedelta(days=29),key=f"{key}_start")
    end=b.date_input("Hasta",value=date.today(),key=f"{key}_end")
    if start>end:
        st.warning("La fecha inicial no puede ser posterior a la final.")
        return None
    return str(start),str(end)


def call_stats(stats,name,*args):
    if stats is MISSING: return MISSING
    fn=getattr(stats,name,None)
    if not callable(fn):
        st.caption(f"{name} todavía no está disponible en el motor.")
        return MISSING
    result=safe(fn,*args)
    if result is not MISSING and not isinstance(result,pd.DataFrame):
        st.warning(f"{name} no devolvió un DataFrame.")
        return MISSING
    return result


def stat_panel(stats,name,args,title,x=None,y=None,kind="bar",color=BLUE):
    with st.container(border=True):
        heading(title)
        result=call_stats(stats,name,*args)
        if result is MISSING: return
        if x and y:
            axis="name" if x=="product_id" and "name" in result and result.name.notna().all() else x
            chart(result,axis,y,kind,color,height=270)
        with st.expander("Datos del análisis",expanded=not bool(x and y)):
            show_table(result)


def choose_product(backend,key,allow_manual=False):
    result=safe(backend.products,quiet=True)
    df=frame(result)
    options={str(row.id):str(row.get("name",row.id)) for _,row in df.iterrows()} if "id" in df else {}
    if options:
        ids=list(options)
        if backend.demo and "stock" in df:
            ids=sorted(ids,key=lambda p: (not bool((df.loc[df.id.astype(str)==p,"stock"]>0).any()),p))
        if allow_manual:
            ids=[*ids,None]
        selected=st.selectbox("Producto",ids,format_func=lambda p:f"{p} · {options[p]}" if p is not None else "Ingresar otro código",key=key)
        if selected is None and allow_manual: return st.text_input("Código del producto",key=f"{key}_manual").strip()
        return selected
    return st.text_input("Código del producto",key=key)


def render_overview(backend):
    hero("Resumen","Estado del inventario y actividad comercial de la ferretería.",backend.demo)
    raw=safe(backend.products); p=catalog_view(flatten(raw),backend.demo); events=safe(backend.events); e=flatten(events)
    stock=pd.to_numeric(p.get("stock",pd.Series(dtype=float)),errors="coerce")
    minimum=pd.to_numeric(p.get("minimum_stock",pd.Series(index=p.index,dtype=float)),errors="coerce")
    known="stock" in p and "minimum_stock" in p
    low=p[stock<minimum] if known else pd.DataFrame()
    if not backend.demo:
        alerts=safe(backend.inventory.low_stock,quiet=True)
        if not known and alerts is not MISSING:
            fallback_low=catalog_view(flatten(alerts))
            if {"stock","minimum_stock"}.issubset(fallback_low): low=fallback_low[pd.to_numeric(fallback_low.stock,errors="coerce")<pd.to_numeric(fallback_low.minimum_stock,errors="coerce")]
            known=True
    pcount=len(p) if raw is not MISSING else MISSING
    if raw is not MISSING and not pcount: known=True
    stats=backend.statistics() if backend.demo else HybridStatistics(backend)
    value=MISSING
    if stats is not MISSING:
        val=safe(stats.inventory_value,quiet=True)
        if isinstance(val,pd.DataFrame) and not is_sample(val) and "inventory_value" in val and val.inventory_value.notna().all(): value=val.inventory_value.sum()
    cards=st.columns(4)
    for col,label,v,note,accent in zip(cards,["Productos activos","Valor del inventario","Unidades en stock","Bajo el mínimo"],[numeric(pcount),numeric(value,True),numeric(stock.sum() if raw is not MISSING and (p.empty or "stock" in p and stock.notna().all()) else MISSING),numeric(len(low) if known else MISSING)],["Referencias activas","Valorizado al costo","Existencias actuales",f"{int((stock==0).sum())} productos agotados" if "stock" in p else "Sin datos de stock"],[BLUE,TEAL,BLUE,AMBER]):
        with col: kpi(label,v,note,accent)
    a,b,c=st.columns(3)
    if a.button("+ Nuevo producto",type="primary",use_container_width=True): st.session_state.product_section="Registrar"; navigate("Productos")
    if b.button("Registrar entrada",use_container_width=True): st.session_state.movement_kind="Entrada"; navigate("Movimientos")
    if c.button("Registrar salida",use_container_width=True): st.session_state.movement_kind="Salida"; navigate("Movimientos")
    left,right=st.columns([1.65,1])
    with left:
        with st.container(border=True):
            heading("Actividad comercial","Unidades vendidas durante los últimos 30 días")
            result=call_stats(stats,"sales_by_period",str(date.today()-timedelta(days=29)),str(date.today()),"D")
            chart(result,"period","units_sold","line",TEAL,height=240)
    with right:
        with st.container(border=True):
            heading("Estado del catálogo","Disponibilidad y alertas de existencias")
            if "Estado" in p:
                counts=p["Estado"].value_counts().rename_axis("Estado").reset_index(name="Productos")
                chart(counts,"Estado","Productos","donut",height=240)
            else: st.caption("No hay información de existencias.")
    left,right=st.columns([1,1.4])
    with left:
        with st.container(border=True):
            heading("Requieren atención","Productos con existencias por debajo del mínimo")
            show_table(low.sort_values("stock") if "stock" in low and not low.empty else low,["name","stock","minimum_stock","Estado"],height=280)
            if st.button("Ver ajustes y alertas",use_container_width=True): navigate("Ajustes y alertas")
    with right:
        with st.container(border=True):
            heading("Actividad reciente","Últimos eventos de referencias activas" if backend.partial_events else "Últimos eventos registrados")
            show_table(e.head(7),["timestamp","product_id","type","quantity","reason"],height=280)
            if st.button("Ver historial",use_container_width=True): navigate("Historial")
    with st.container(border=True):
        heading("Distribución de existencias","Unidades disponibles por categoría")
        if {"category","stock"}.issubset(p.columns):
            groups=p.assign(category=p.category.fillna("Sin categoría")).groupby("category",as_index=False).stock.sum(min_count=1)
            chart(groups,"category","stock",height=200)


def render_products(backend):
    hero("Productos","Catálogo, existencias, atributos y operaciones por lote.",backend.demo)
    added=st.session_state.pop("ik_added_product",None)
    if added:
        st.session_state.product_section="Catálogo"
        st.session_state.catalog_search=added[0]
        st.session_state.catalog_cat="Todas"
        st.session_state.catalog_status="Todos"
        st.session_state.catalog_inactive=False
        st.session_state.catalog_page=1
        st.success(added[1])
    options=["Catálogo","Registrar","Editar / desactivar","Operaciones múltiples"]
    if st.session_state.get("product_section") not in options: st.session_state.product_section="Catálogo"
    section=st.radio("Vista del catálogo",options,key="product_section",horizontal=True,label_visibility="collapsed")
    if section=="Catálogo":
        with st.container(border=True):
            a,b,c=st.columns([1.7,1,1]); search=a.text_input("Buscar",placeholder="Nombre o código…",key="catalog_search"); inactive=st.checkbox("Incluir productos desactivados",key="catalog_inactive")
            df=catalog_view(flatten(safe(backend.products,inactive)),backend.demo)
            if inactive and backend.active_only: st.caption("En esta versión, el catálogo alternativo solo devuelve productos activos.")
            if not backend.demo and not inactive and "id" in df:
                engine=safe(backend.statistics,quiet=True)
                if engine is not MISSING:
                    values=safe(engine.inventory_value,quiet=True)
                    if isinstance(values,pd.DataFrame) and {"product_id","inventory_value"}.issubset(values.columns) and values.product_id.is_unique:
                        df=df.merge(values[["product_id","inventory_value"]].rename(columns={"product_id":"id"}),on="id",how="left",validate="one_to_one")
            cats=sorted(df.category.dropna().astype(str).unique()) if "category" in df else []
            cat=b.selectbox("Categoría",["Todas",*cats],key="catalog_cat")
            status=c.selectbox("Estado",["Todos","Disponible","Stock bajo","Sin stock","Sin mínimo","Inactivo"],key="catalog_status")
            if search and not df.empty:
                mask=pd.Series(False,index=df.index)
                for field in ("name","id"):
                    if field in df: mask|=df[field].astype(str).str.contains(search,case=False,regex=False)
                df=df[mask]
            if cat!="Todas" and "category" in df: df=df[df.category==cat]
            if status!="Todos" and "Estado" in df: df=df[df.Estado==status]
            a,b=st.columns([2,1]); a.caption(f"{len(df)} referencias en esta vista")
            if df.empty and not backend.demo and not search and cat=="Todas" and status=="Todos":
                st.caption("El inventario está vacío. Registrá un producto o elegí Demostración para recorrer un catálogo preparado.")
            order=b.selectbox("Orden",["Nombre","Código","Stock menor"]+(["Mayor valor"] if "inventory_value" in df else []))
            field={"Nombre":"name","Código":"id","Stock menor":"stock","Mayor valor":"inventory_value"}[order]
            if field in df: df=df.sort_values(field,ascending=order!="Mayor valor",na_position="last")

            page_size=20; pages=max(1,(len(df)+page_size-1)//page_size)
            if st.session_state.get("catalog_page",1)>pages: st.session_state.catalog_page=1
            page=a.number_input(f"Página de {pages}",min_value=1,max_value=pages,value=1,step=1,key="catalog_page") if pages>1 else 1
            show_table(df.iloc[(page-1)*page_size:page*page_size],["id","name","category","stock","minimum_stock","unit_cost","inventory_value","Estado"],height=min(670,39+35*min(len(df),page_size)))
        return
    if section=="Registrar":
        with st.form("add",clear_on_submit=False,border=True):
            heading("Identificación del producto","Los campos código y nombre son obligatorios.")
            a,b=st.columns([1,2]); pid=a.text_input("Código *",placeholder="FER-001"); name=b.text_input("Nombre *",placeholder="Taladro percutor")
            a,b=st.columns([1,2]); category=a.text_input("Categoría",placeholder="Herramientas"); description=b.text_input("Descripción")
            heading("Información comercial","Costo y parámetros para planificar existencias.")
            use_cost=st.checkbox("Registrar costo unitario",value=True)
            a,b,c=st.columns(3); cost=a.number_input("Costo unitario ($)",min_value=0.0,step=10.0);minimum=b.number_input("Stock mínimo",min_value=0,step=1);lead=c.number_input("Plazo de entrega (días)",min_value=0,value=5,step=1)
            with st.expander("Atributos personalizados · opcional"): extra=st.text_area("JSON","{}",height=90)
            if st.form_submit_button("Registrar producto",type="primary"):
                try:
                    if not pid.strip() or not name.strip(): raise ValueError("Completá el código y el nombre.")
                    attrs=json.loads(extra)
                    if not isinstance(attrs,dict): raise ValueError("Los atributos deben ser un objeto JSON.")
                    attrs.update(minimum_stock=int(minimum),lead_time_days=int(lead))
                    if use_cost: attrs["unit_cost"]=float(cost)
                    code=pid.strip()
                    created=safe(backend.inventory.add_one,code,name.strip(),category=category.strip() or None,description=description.strip() or None,attributes=attrs)
                    if created is not MISSING:
                        confirmed=safe(backend.inventory.get_one,code,quiet=True)
                        if confirmed is MISSING or flatten(confirmed).empty or str(flatten(confirmed).iloc[0].get("id"))!=code:
                            st.warning("El alta respondió, pero no se pudo confirmar por consulta. No repitas el alta sin revisar el catálogo.")
                        else:
                            note="Producto registrado correctamente."
                            if backend.demo:
                                note="Producto de demostración registrado"+(" · alta validada con InventoryKit." if getattr(backend.inventory,"last_verified",False) else " · operación simulada.")
                            st.session_state.ik_added_product=(code,note)
                            st.rerun()
                except Exception as ex: st.warning(str(ex))
        return
    if section=="Editar / desactivar":
        pid=choose_product(backend,"edit_pid")
        if not pid: return
        current=safe(backend.inventory.get_one,pid); d=flatten(current)
        if d.empty: return
        row=d.iloc[0].to_dict()
        with st.form(f"edit_{pid}"):
            heading("Datos del producto",pid)
            a,b=st.columns(2); name=a.text_input("Nombre",str(row.get("name") or "")); cat=b.text_input("Categoría",str(row.get("category") or "")); desc=st.text_input("Descripción",str(row.get("description") or ""))
            a,b,c=st.columns(3)
            old_cost=row.get("unit_cost");old_min=row.get("minimum_stock");old_lead=row.get("lead_time_days")
            cost=a.number_input("Costo unitario ($)",min_value=0.0,value=float(old_cost) if pd.notna(old_cost) else 0.0)
            minimum=b.number_input("Stock mínimo",min_value=0,value=int(old_min) if pd.notna(old_min) else 0)
            lead=c.number_input("Plazo de entrega",min_value=0,value=int(old_lead) if pd.notna(old_lead) else 0)
            update_attrs=st.checkbox("Actualizar también los tres parámetros comerciales",value=False)
            with st.expander("Cambios personalizados"): extras=st.text_area("JSON","{}",help='Ejemplo: {"attributes.brand": "Bosch"}')
            if st.form_submit_button("Guardar cambios",type="primary"):
                try:
                    changes=json.loads(extras)
                    if not isinstance(changes,dict): raise ValueError("Cambios inválidos.")
                    changes.update(name=name,category=cat or None,description=desc or None)
                    if update_attrs: changes.update({"attributes.unit_cost":float(cost),"attributes.minimum_stock":int(minimum),"attributes.lead_time_days":int(lead)})
                    result=safe(backend.update,pid,changes)
                    if result is not MISSING: st.success(f"Productos modificados: {result}")
                except Exception as ex: st.warning(str(ex))
        with st.expander("Desactivar producto"):
            stock=safe(backend.inventory.stock,pid,quiet=True);st.caption(f"Stock actual: {numeric(stock)}. La baja requiere stock cero y conserva el historial.")
            confirm=st.checkbox("Confirmo la desactivación",key=f"confirm_delete_{pid}")
            if st.button("Desactivar producto",disabled=not confirm or stock is MISSING or stock!=0):
                if safe(backend.inventory.delete_one,pid) is not MISSING: st.session_state.ik_notice="Producto desactivado.";st.rerun()
        return
    operations={"Altas":"add_many","Consultas por ID":"get_many","Entradas":"receive_many","Salidas":"remove_many","Bajas":"delete_many"}
    examples={"add_many":[{"id":"N001","name":"Producto nuevo"}],"get_many":["H001","H002"],"receive_many":[{"id":"H001","quantity":3}],"remove_many":[{"id":"H001","quantity":1}],"delete_many":["N001"]}
    action=operations[st.selectbox("Operación",list(operations))]
    with st.form(f"batch_{action}"):
        heading("Operación por lote","Las operaciones de escritura se ejecutan de forma atómica según el contrato de InventoryKit.")
        text=st.text_area("Lista de registros JSON",json.dumps(examples[action],indent=2,ensure_ascii=False),height=180)
        if st.form_submit_button("Ejecutar lote",type="primary"):
            try:
                items=json.loads(text)
                if not isinstance(items,list): raise ValueError("Se esperaba una lista.")
                result=safe(backend.batch,action,items)
                if result is not MISSING: st.success("Lote completado.");show_table(result)
            except Exception as ex: st.warning(str(ex))


def render_movements(backend):
    hero("Movimientos","Registrá ingresos y egresos y consultá la actividad del inventario.",backend.demo)
    left,right=st.columns([1,1.55])
    with left:
        with st.container(border=True):
            heading("Nuevo movimiento","Seleccioná un producto y verificá el saldo resultante.")
            kind=st.radio("Tipo",["Entrada","Salida"],horizontal=True,key="movement_kind")
            pid=choose_product(backend,"movement_pid")
            current=safe(backend.inventory.stock,pid,quiet=True) if pid else MISSING
            qty=st.number_input("Cantidad",min_value=1,step=1,key="move_qty")
            options=["Sin especificar","Compra","Devolución","Otro"] if kind=="Entrada" else ["Sin especificar","Venta","Pérdida","Devolución","Otro"]
            move_fn=backend.inventory.receive_one if kind=="Entrada" else backend.inventory.remove_one
            attrs_supported="attributes" in inspect.signature(move_fn).parameters
            if not attrs_supported: options=["Sin especificar"]
            reason=st.selectbox("Motivo",options,key=f"move_reason_{kind}")
            price=st.number_input("Precio unitario de venta ($)",min_value=0.0,step=1.0) if reason=="Venta" else None
            metadata_pending=False
            delta=int(qty)*(1 if kind=="Entrada" else -1)
            after=current+delta if current is not MISSING else MISSING
            a,b=st.columns(2)
            with a: kpi("Stock actual",numeric(current),"Antes del movimiento",BLUE)
            with b: kpi("Stock resultante",numeric(after),f"Variación: {delta:+d}",TEAL if after is not MISSING and after>=0 else "#c34747")
            bad=after is not MISSING and after<0
            if bad: st.warning("La cantidad supera las existencias disponibles.")
            if st.button("Confirmar movimiento",type="primary",disabled=not pid or current is MISSING or bad or metadata_pending,use_container_width=True):
                codes={"Compra":"purchase","Venta":"sale","Pérdida":"loss","Devolución":"return","Otro":"other"}
                attrs={"reason":codes[reason]} if reason in codes else {}
                if price is not None: attrs["unit_price"]=float(price)
                if safe(backend.movement,kind,pid,int(qty),attrs) is not MISSING: st.session_state.ik_notice="Movimiento registrado correctamente.";st.rerun()
    with right:
        with st.container(border=True):
            d=flatten(safe(backend.events,100))
            heading("Actividad reciente","Referencias activas · últimos 100 eventos" if backend.partial_events else "Últimos 100 eventos · registro cronológico")
            if "type" in d: d=d[d.type.isin(SIGNS)]
            a,b=st.columns(2); selection=a.selectbox("Movimiento",["Todos",*SIGNS],format_func=lambda t:MOVEMENT_LABELS.get(t,t)); only=b.checkbox("Solo producto seleccionado")
            if selection!="Todos" and "type" in d: d=d[d.type==selection]
            if only and "product_id" in d: d=d[d.product_id==pid]
            show_table(d,["timestamp","product_id","type","quantity","reason","unit_price"],height=445)



def render_history(backend):
    hero("Historial","Trazabilidad del inventario y consulta de existencias a una fecha determinada.",backend.demo)
    with st.container(border=True):
        pid=choose_product(backend,"history_pid",allow_manual=True)
        if not pid: return
        current=safe(backend.inventory.stock,pid,quiet=True)
        a,b=st.columns([1,2])
        with a: kpi("Stock actual",numeric(current),"Unidades disponibles",TEAL)
        with b:
            with st.form("historical",border=False):
                x,y=st.columns(2); d=x.date_input("Fecha UTC"); t=y.time_input("Hora UTC")
                if st.form_submit_button("Consultar stock histórico",type="primary"):
                    result=safe(backend.inventory.stock_at,pid,f"{d} {t}")
                    if result is not MISSING: st.session_state.ik_historical=((backend.demo,pid),str(d),str(t),result)
            saved=st.session_state.get("ik_historical")
            if saved and saved[0]==(backend.demo,pid): st.caption(f"Existencias el {saved[1]} a las {saved[2]} UTC: {saved[3]} unidades")
    history=safe(backend.inventory.history,pid)
    df=flatten(history)
    if {"timestamp","type","quantity"}.issubset(df.columns):
        d=df.copy();d["timestamp"]=pd.to_datetime(d.timestamp,utc=True,format="mixed",errors="coerce");d=d.sort_values(["timestamp","id"] if "id" in d else ["timestamp"])
        if backend.demo:
            d["stock"]=(pd.to_numeric(d.quantity,errors="coerce")*d.type.map(SIGNS).fillna(0)).cumsum()
            with st.container(border=True):
                heading("Evolución del producto","Saldo de los eventos de demostración")
                chart(d,"timestamp","stock","line",TEAL,height=220)
        else:
            with st.container(border=True):
                heading("Evolución del producto","Existencias históricas devueltas por InventoryKit")
                stats=safe(backend.statistics,quiet=True)
                series=MISSING
                if stats is not MISSING and not d.empty and d.timestamp.notna().any():
                    fn=getattr(stats,"stock_evolution",None)
                    if callable(fn): series=safe(fn,str(d.timestamp.min().date()),str(date.today()),quiet=True)
                    if isinstance(series,pd.DataFrame) and "product_id" in series:
                        series=series[series.product_id==pid]
                if isinstance(series,pd.DataFrame) and not series.empty:
                    axis=next((k for k in ("timestamp","date","period") if k in series),"timestamp")
                    chart(series,axis,"stock","line",TEAL,height=220)
                else:
                    st.caption("La curva de stock histórico está pendiente. Se muestran las cantidades de los eventos reales, sin estimar el saldo.")
                    movements=d[d.type.isin(SIGNS)].copy()
                    if not movements.empty: chart(movements,"timestamp","quantity",color=TEAL,height=220)
        df=d.sort_values("timestamp",ascending=False)
    with st.container(border=True):
        heading("Registro de actividad","Cada movimiento conserva su fecha y cantidad original")
        if "type" in df:
            types=st.multiselect("Filtrar por movimiento",list(df.type.unique()),format_func=lambda t:MOVEMENT_LABELS.get(t,t),key="history_types")
            if types: df=df[df.type.isin(types)]
        show_table(df,["timestamp","type","quantity","stock","reason","unit_price"])



def render_adjustments(backend):
    hero("Ajustes y alertas","Conciliación física y control de niveles mínimos.",backend.demo)
    p=catalog_view(flatten(safe(backend.products)),backend.demo)
    status=p.get("Estado",pd.Series(dtype=str))
    a,b,c=st.columns(3)
    with a: kpi("Sin stock",numeric(int((status=="Sin stock").sum()) if "Estado" in p else MISSING),"Revisión inmediata", "#c34747")
    with b: kpi("Stock bajo",numeric(int((status=="Stock bajo").sum()) if "Estado" in p else MISSING),"Por debajo del mínimo",AMBER)
    with c: kpi("Sin mínimo",numeric(int((status=="Sin mínimo").sum()) if "Estado" in p else MISSING),"Referencias sin umbral",BLUE)
    left,right=st.columns(2)
    with left:
        with st.container(border=True):
            heading("Conciliar inventario","Registrar el conteo físico como un evento de ajuste.")
            pid=choose_product(backend,"adjust_pid")
            current=safe(backend.inventory.stock,pid,quiet=True) if pid else MISSING
            actual=st.number_input("Cantidad contada",min_value=0,value=int(current) if current is not MISSING else 0,step=1,key=f"actual_{pid}")
            st.caption(f"Stock registrado: {numeric(current)} · Diferencia: {actual-int(current):+d}" if current is not MISSING else "Stock no disponible")
            if st.button("Confirmar ajuste",type="primary",disabled=not pid or current is MISSING,use_container_width=True):
                if actual==current: st.info("El conteo coincide con el stock registrado.")
                elif safe(backend.inventory.adjust_stock,pid,int(actual)) is not MISSING: st.session_state.ik_notice="Ajuste registrado."; st.rerun()
    with right:
        with st.container(border=True):
            heading("Configurar mínimo","Definir el umbral de reposición de un producto.")
            pid=choose_product(backend,"minimum_pid")
            row=p[p.id==pid] if "id" in p else pd.DataFrame()
            old=row.minimum_stock.iloc[0] if "minimum_stock" in row and not row.empty else None
            minimum=st.number_input("Stock mínimo",min_value=0,value=int(old) if pd.notna(old) else 0,step=1,key=f"min_{pid}")
            if st.button("Guardar mínimo",type="primary",disabled=not pid,use_container_width=True):
                if safe(backend.inventory.set_minimum_stock,pid,int(minimum)) is not MISSING: st.session_state.ik_notice="Mínimo actualizado.";st.rerun()
    with st.container(border=True):
        heading("Alertas de existencias","Productos agotados o por debajo del mínimo configurado")
        alerts=p[status.isin(["Stock bajo","Sin stock"])] if "Estado" in p else catalog_view(flatten(safe(backend.inventory.low_stock))) if not backend.demo else pd.DataFrame()
        show_table(alerts,["id","name","category","stock","minimum_stock","Estado"])



def demo_query(rows, filters, projection, ordering, skip, limit):
    # Consulta de demostración únicamente; el modo real delega al compilador de InventoryKit.
    def field(row,key):
        current=row
        for part in key.split("."):
            if not isinstance(current,dict) or part not in current: return MISSING
            current=current[part]
        return current
    def match(row,conditions):
        for key,value in conditions.items():
            if key=="$and":
                if not all(match(row,v) for v in value): return False
                continue
            if key=="$or":
                if not any(match(row,v) for v in value): return False
                continue
            actual=field(row,key); ops=value if isinstance(value,dict) else {"$eq":value}
            for op,expected in ops.items():
                if op=="$exists": ok=(actual is not MISSING)==expected
                elif actual is MISSING: ok=False
                else:
                    try:
                        comparisons={"$eq":lambda:actual==expected,"$ne":lambda:actual!=expected,"$gt":lambda:actual>expected,"$gte":lambda:actual>=expected,"$lt":lambda:actual<expected,"$lte":lambda:actual<=expected,"$in":lambda:actual in expected,"$nin":lambda:actual not in expected,"$contains":lambda:isinstance(actual,str) and expected in actual}
                        if op not in comparisons: raise ValueError(f"Operador desconocido: {op}")
                        ok=comparisons[op]()
                    except TypeError: ok=False
                if not ok: return False
        return True
    result=[deepcopy(r) for r in rows if match(r,filters)]
    if ordering and any(type(v) is not int or v not in (1,-1) for v in ordering.values()): raise ValueError("Sort requiere 1 o -1.")
    order=dict(ordering); order.setdefault("id",1)
    for key,direction in reversed(list(order.items())):
        def sort_key(row):
            v=field(row,key)
            return (v is MISSING or v is None,type(v).__name__, v if isinstance(v,(str,int,float,bool)) else str(v))
        result.sort(key=sort_key,reverse=direction==-1)
    if projection:
        if any(type(v) is not int or v not in (0,1) for v in projection.values()) or len(set(projection.values()))!=1: raise ValueError("Projection no permite mezclar inclusión y exclusión.")
        if 1 in projection.values(): result=[{k:(None if field(r,k) is MISSING else field(r,k)) for k in projection} for r in result]
        else:
            for r in result:
                for k in projection:
                    parts=k.split("."); target=r
                    for part in parts[:-1]: target=target.get(part,{}) if isinstance(target,dict) else {}
                    if isinstance(target,dict): target.pop(parts[-1],None)
    return result[skip:skip+limit]


def render_queries(backend):
    hero("Consultas avanzadas","Construí consultas con Filter, Projection y Sort sin escribir SQL.",backend.demo)
    entity=st.radio("Entidad",["Productos","Eventos"],horizontal=True,key="query_entity")
    fields=["id","name","category","description","stock","active","attributes.unit_cost","attributes.minimum_stock","attributes.lead_time_days"] if entity=="Productos" else ["id","product_id","type","quantity","timestamp","attributes.reason","attributes.unit_price","attributes.unit_cost"]
    mode=st.radio("Modo",["Constructor visual","Editor JSON"],horizontal=True,key="query_mode")
    with st.container(border=True):
        if mode=="Constructor visual":
            heading("1. Condiciones","Combiná condiciones con AND u OR. Elegí cero condiciones para consultar todos los registros.")
            a,b=st.columns(2); count=a.number_input("Cantidad de condiciones",min_value=0,max_value=6,value=1,step=1);logic=b.selectbox("Combinar con",["AND","OR"])
            conditions=[]; errors=[]
            labels={"$eq":"Igual a","$ne":"Distinto de","$gt":"Mayor que","$gte":"Mayor o igual","$lt":"Menor que","$lte":"Menor o igual","$contains":"Contiene","$in":"En la lista","$nin":"Fuera de la lista","$exists":"Existe"}
            numeric_fields={"stock","quantity","attributes.unit_cost","attributes.minimum_stock","attributes.lead_time_days","attributes.unit_price"}
            if entity=="Eventos": numeric_fields.add("id")
            for i in range(int(count)):
                a,b,c=st.columns([1.2,1,1.5]);field=a.selectbox(f"Campo {i+1}",fields,index=fields.index("stock" if entity=="Productos" else "quantity") if i==0 else 0,key=f"q_field_{entity}_{i}")
                operators=[o for o in labels if not (o=="$contains" and (field in numeric_fields or field=="active")) and not (field=="active" and o in ("$gt","$gte","$lt","$lte"))]
                op=b.selectbox(f"Operador {i+1}",operators,index=operators.index("$gte") if i==0 and "$gte" in operators else 0,format_func=lambda v:labels[v],key=f"q_op_{entity}_{i}_{field}")
                if op=="$exists": value=c.selectbox(f"Valor {i+1}",[True,False],key=f"q_exists_{entity}_{i}")
                elif op in ("$in","$nin"):
                    text=c.text_input(f"Lista {i+1} (JSON)",'[]',key=f"q_list_{entity}_{i}")
                    try:
                        value=json.loads(text)
                        if not isinstance(value,list) or not value: raise ValueError("Ingresá una lista no vacía.")
                    except Exception as e: errors.append(str(e)); value=[]
                elif field in numeric_fields: value=c.number_input(f"Valor {i+1}",value=10.0,key=f"q_number_{entity}_{i}")
                elif field=="active": value=c.selectbox(f"Valor {i+1}",[True,False],key=f"q_bool_{entity}_{i}")
                else: value=c.text_input(f"Valor {i+1}",key=f"q_text_{entity}_{i}")
                conditions.append({field:{op:value}})
            filters=conditions[0] if len(conditions)==1 else {"$and" if logic=="AND" else "$or":conditions} if conditions else {}
            heading("2. Columnas y orden","Elegí qué campos devolver y en qué orden.")
            a,b,c=st.columns([1.6,1,1]); included=a.multiselect("Columnas a devolver",fields,key=f"q_projection_{entity}");sort=b.selectbox("Ordenar por",["Sin orden explícito",*fields],key=f"q_sort_{entity}");direction=c.selectbox("Dirección",["Ascendente","Descendente"])
            projection={f:1 for f in included};ordering={sort:1 if direction=="Ascendente" else -1} if sort!="Sin orden explícito" else {}
        else:
            a,b,c=st.columns(3); f=a.text_area("Filter","{}",height=130);p=b.text_area("Projection","{}",height=130);o=c.text_area("Sort","{}",height=130)
            errors=[]
            try:
                filters,projection,ordering=map(json.loads,(f,p,o))
                if not all(isinstance(x,dict) for x in (filters,projection,ordering)): raise ValueError("Se requieren objetos JSON.")
            except Exception as ex: errors.append(str(ex));filters=projection=ordering={}
        a,b,c=st.columns(3);limit=a.number_input("Límite",min_value=1,max_value=1000,value=50,step=1);skip=b.number_input("Desplazamiento",min_value=0,value=0,step=1);inactive=c.checkbox("Incluir inactivos",disabled=entity!="Productos")
        with st.expander("Ver llamada a la biblioteca",expanded=False):
            st.code(f"inventory.{'find' if entity=='Productos' else 'find_events'}(\n    filter={('Filter('+repr(filters)+')') if filters else None},\n    projection={('Projection('+repr(projection)+')') if projection else None},\n    sort={('Sort('+repr(ordering)+')') if ordering else None},\n    limit={limit}, skip={skip}{', include_inactive='+repr(inactive) if entity=='Productos' else ''}\n)",language="python")
        if errors: st.warning(" · ".join(errors))
        if st.button("Ejecutar consulta",type="primary",disabled=bool(errors)):
            try:
                if backend.demo:
                    try:
                        from inventorykit import Filter,Projection,Sort
                    except ImportError:
                        pass
                    else:
                        if filters: Filter(filters)
                        if projection: Projection(projection)
                        if ordering: Sort(ordering)
                    rows=backend.products(inactive) if entity=="Productos" else backend.events();result=demo_query(rows,filters,projection,ordering,int(skip),int(limit))
                else:
                    from inventorykit import Filter,Projection,Sort
                    args=dict(filter=Filter(filters) if filters else None,projection=Projection(projection) if projection else None,sort=Sort(ordering) if ordering else None,limit=int(limit),skip=int(skip))
                    if entity=="Productos": args["include_inactive"]=inactive
                    fn=backend.inventory.find if entity=="Productos" else backend.inventory.find_events
                    query_source="Consulta ejecutada por InventoryKit"
                    try:
                        result=fn(**args)
                        if not isinstance(result,list): raise NotImplementedError("La consulta no devolvió una lista")
                    except Exception as error:
                        if not backend.sample_allowed or not unavailable(error): raise
                        sample=demo_backend()
                        rows=sample.products(inactive) if entity=="Productos" else sample.events()
                        result=demo_query(rows,filters,projection,ordering,int(skip),int(limit))
                        query_source="Datos de prueba · consulta real pendiente"
                if result is not MISSING: st.session_state.ik_query_result=(backend.demo,entity,result,"DEMO · Datos simulados" if backend.demo else query_source)
                else: st.session_state.pop("ik_query_result",None)
            except Exception as ex: st.warning(str(ex));st.session_state.pop("ik_query_result",None)
    saved=st.session_state.get("ik_query_result")
    if saved and saved[:2]==(backend.demo,entity):
        with st.container(border=True):
            heading("Resultado de la última consulta",f"{len(saved[2])} filas devueltas")
            if len(saved)>3: st.caption(saved[3])
            show_table(saved[2])


def render_sales(backend,stats):
    hero("Ventas y demanda","Seguimiento de las ventas, productos líderes y períodos de mayor actividad.",backend.demo)
    with st.container(border=True):
        dates=date_range("sales")
        a,b=st.columns(2);frequency=a.selectbox("Agrupar por",["D","W","M"],format_func=lambda v:{"D":"Día","W":"Semana","M":"Mes"}[v]);limit=b.number_input("Productos en el ranking",min_value=1,max_value=30,value=8)
    if not dates: return
    result=call_stats(stats,"sales_by_period",*dates,frequency)
    top=call_stats(stats,"top_products",*dates,int(limit))
    unit=result.units_sold.sum() if isinstance(result,pd.DataFrame) and "units_sold" in result else MISSING
    sales=result.sales_count.sum() if isinstance(result,pd.DataFrame) and "sales_count" in result else MISSING
    
    a,b,c=st.columns(3)
    with a: kpi("Unidades vendidas",numeric(unit),"De prueba" if is_sample(result) else "En el período",TEAL)
    with b: kpi("Operaciones de venta",numeric(sales),"De prueba" if is_sample(result) else "En el período",BLUE)
    with c: kpi("Unidades por venta",f"{unit/sales:.1f}" if unit is not MISSING and sales is not MISSING and sales>0 else "—","De prueba" if is_sample(result) else "Promedio del período",BLUE)
    with st.container(border=True):
        heading("Evolución de ventas","Datos de prueba" if is_sample(result) else "Unidades por período seleccionado")
        chart(result,"period","units_sold","line",TEAL,height=290)
        with st.expander("Datos del período"): show_table(result)
    left,right=st.columns(2)
    with left:
        with st.container(border=True):
            heading("Productos más vendidos","Datos de prueba" if is_sample(top) else "Ranking por volumen de unidades")
            chart(top,"name" if isinstance(top,pd.DataFrame) and "name" in top and top.name.notna().all() else "product_id","units_sold",color=BLUE,height=270)
            with st.expander("Datos del ranking"): show_table(top)
    with right: stat_panel(stats,"least_sold_products",(*dates,int(limit)),"Productos menos vendidos","product_id","units_sold",color=AMBER)
    left,right=st.columns(2)
    with left: stat_panel(stats,"peak_periods",(*dates,frequency),"Períodos de mayor demanda","period","units_sold")
    with right: stat_panel(stats,"movement_summary",dates,"Resumen de movimientos","type","units",color=TEAL)


def render_stock(backend,stats):
    hero("Stock y rotación","Evolución de las existencias y detección de inventario inmovilizado.",backend.demo)
    with st.container(border=True): dates=date_range("stock")
    if not dates: return
    with st.container(border=True):
        heading("Evolución histórica","Seleccioná una referencia para ver sus existencias diarias")
        d=call_stats(stats,"stock_evolution",*dates)
        if d is not MISSING:
            if "product_id" in d and not d.empty:
                ids=d.product_id.dropna().unique().tolist()
                if ids:
                    names=flatten(safe(backend.products,quiet=True)); lookup=dict(zip(names.id,names.name)) if {"id","name"}.issubset(names.columns) else {}
                    pid=st.selectbox("Producto",ids,format_func=lambda p:f"{p} · {lookup.get(p,p)}",key="chart_pid");d=d[d.product_id==pid]
            timestamp="timestamp" if "timestamp" in d else "date" if "date" in d else "period"
            chart(d,timestamp,"stock","line",TEAL,height=300)
            with st.expander("Datos históricos"): show_table(d)
    left,right=st.columns([1.1,1])
    with left: stat_panel(stats,"stock_turnover",dates,"Rotación por producto","product_id","turnover")
    with right:
        with st.container(border=True):
            heading("Inventario de baja demanda","Referencias con stock que no registraron ventas")
            days=st.number_input("Días sin demanda",min_value=1,value=30,step=1)
            result=call_stats(stats,"dead_stock",int(days));show_table(result)


def render_abc(backend,stats):
    hero("Valor y ABC","Capital inmovilizado y contribución de cada referencia a los ingresos.",backend.demo)
    val=call_stats(stats,"inventory_value")
    total=val.inventory_value.sum() if isinstance(val,pd.DataFrame) and "inventory_value" in val and val.inventory_value.notna().all() else MISSING
    a,b=st.columns([1,2])
    with a: kpi("Valor del inventario",numeric(total,True),"Datos de prueba" if is_sample(val) else "Costo de existencias actuales",TEAL)
    with b: st.caption("La valorización se realiza a costo unitario. La clasificación ABC utiliza los ingresos de ventas del período; son métricas distintas.")
    with st.container(border=True):
        heading("Valor por producto","Datos de prueba" if is_sample(val) else "Distribución del capital de inventario")
        if isinstance(val,pd.DataFrame): chart(val.head(15),"name" if "name" in val and val.name.notna().all() else "product_id","inventory_value",color=TEAL,height=290)
        with st.expander("Detalle de valorización"): show_table(val)
    with st.container(border=True):
        dates=date_range("abc")
        a,b=st.columns(2);at=a.slider("Umbral A (%)",1,98,80);bt=b.slider("Umbral B (%)",2,99,95)
    if not dates: return
    if at>=bt: st.warning("El umbral A debe ser menor que B.");return
    result=call_stats(stats,"abc_analysis",*dates,at/100,bt/100)
    if result is MISSING or result.empty: return
    if {"abc_class","revenue"}.issubset(result.columns):
        cols=st.columns(3)
        for col,group,color in zip(cols,"ABC",[BLUE,TEAL,AMBER]):
            subset=result[result.abc_class==group]
            with col: kpi(f"Clase {group}",numeric(subset.revenue.sum(),True),f"{len(subset)} productos"+(" · Prueba" if is_sample(result) else ""),color)
        l,r=st.columns([1,1.6])
        with l:
            with st.container(border=True):
                heading("Distribución ABC","Datos de prueba" if is_sample(result) else "Ingresos por clase")
                groups=result.groupby("abc_class",as_index=False).revenue.sum(); groups.attrs.update(result.attrs)
                chart(groups,"abc_class","revenue","donut",height=260)
        with r:
            with st.container(border=True):
                heading("Contribución acumulada","Datos de prueba" if is_sample(result) else "Pareto de ingresos por producto")
                if "cumulative_percentage" in result and "product_id" in result:
                    d=result.copy(); d["cumulative_percentage"]=pd.to_numeric(d.cumulative_percentage,errors="coerce")
                    if d.cumulative_percentage.max()<=1: d["cumulative_percentage"]*=100
                    d["rank"]=range(1,len(d)+1)
                    x={"field":"rank","type":"ordinal","title":"Producto por orden de ingresos","axis":{"labelAngle":0}}
                    spec={"height":255,"padding":{"top":12,"left":8,"right":12,"bottom":12},"config":{"view":{"stroke":None},"axis":{"gridColor":"#e2eaf0","gridDash":[3,5],"labelColor":"#4c6478","titleColor":"#4c6478"}},"layer":[{"mark":{"type":"bar","cornerRadiusEnd":5},"encoding":{"x":x,"y":{"field":"revenue","type":"quantitative","title":"Ingresos ($)"},"color":{"field":"abc_class","scale":{"domain":["A","B","C"],"range":[BLUE,TEAL,AMBER]},"legend":None},"tooltip":[{"field":"product_id"},{"field":"revenue","format":",.2f"},{"field":"abc_class"}]}},{"mark":{"type":"line","color":"#946019","point":{"filled":True,"size":24},"strokeWidth":2.8,"strokeCap":"round","strokeJoin":"round"},"encoding":{"x":x,"y":{"field":"cumulative_percentage","type":"quantitative","title":"Acumulado (%)","scale":{"domain":[0,100]},"axis":{"orient":"right","grid":False}},"tooltip":[{"field":"cumulative_percentage","format":".1f"}]}}],"resolve":{"scale":{"y":"independent"}}}
                    spec["background"]="#ffffff";spec["config"]["background"]="#ffffff";spec["config"]["axis"].update({"labelFontSize":12,"titleFontSize":12,"tickCount":4,"domain":False,"ticks":False,"labelPadding":8,"titlePadding":10,"gridOpacity":0.7});spec["layer"][0]["encoding"]["x"]["axis"]["grid"]=False;spec["layer"][1]["encoding"]["x"]["axis"]["grid"]=False;render_vega(d,spec)
                else: chart(result,"product_id","revenue")
    with st.container(border=True): heading("Detalle de clasificación");show_table(result)


def render_restock(backend,stats):
    hero("Reposición","Simulá un plan de compras según el consumo y el horizonte de cobertura.",backend.demo)
    with st.container(border=True):
        heading("Parámetros del plan","Período de demanda histórica y condiciones de reposición")
        dates=date_range("restock")
        a,b=st.columns(2);coverage=a.slider("Días de cobertura",1,90,30);safety=b.slider("Días de seguridad",0,30,5)
    if not dates: return
    recommendation=call_stats(stats,"restock_recommendations",*dates,int(coverage),int(safety))
    if isinstance(recommendation,pd.DataFrame) and "restock_quantity" in recommendation:
        
        amounts=pd.to_numeric(recommendation.restock_quantity,errors="coerce");known=amounts.notna();needed=amounts>0
        a,b,c=st.columns(3)
        with a: kpi("Referencias a reponer",numeric(int(needed.sum())),"Datos de prueba" if is_sample(recommendation) else "Cantidad positiva sugerida",AMBER)
        with b: kpi("Unidades a comprar",numeric(amounts.sum() if known.any() else MISSING),"Datos de prueba" if is_sample(recommendation) else "Total de sugerencias conocidas",TEAL)
        with c: kpi("Sin datos suficientes",numeric(int((~known).sum())),"Datos de prueba" if is_sample(recommendation) else "Revisar información",BLUE)
        with st.container(border=True):
            heading("Prioridad de reposición","Ordenada por cantidad recomendada")
            d=recommendation.loc[needed].sort_values("restock_quantity",ascending=False);d.attrs.update(recommendation.attrs);chart(d.head(12),"name" if "name" in d and d.name.notna().all() else "product_id","restock_quantity",color=TEAL,height=265)
            show_table(recommendation)
    stat_panel(stats,"minimum_stock",(*dates,int(safety)),"Puntos de reposición","product_id","reorder_point")


def render_sources(backend):
    hero("Fuentes de datos","Conectá datasets externos para analizarlos sin modificar el inventario local.",backend.demo)
    with st.container(border=True):
        heading("Origen activo","Las fuentes analíticas son independientes de las operaciones de gestión.")
        a,b,c=st.columns(3)
        with a: kpi("Fuente", "Demo" if backend.demo else st.session_state.get("external_label","Inventario local").split(" · ")[0],"Dataset seleccionado",BLUE)
        with b: kpi("Entorno","Prueba" if backend.demo else "Real","No se mezclan registros",AMBER if backend.demo else TEAL)
        with c: kpi("Destino","Analítica","Sin escritura de datos externos",BLUE)
    if backend.demo:
        st.info("La demostración utiliza su propio catálogo y movimientos. En Inventario real podés conectar otras fuentes de análisis.")
        with st.container(border=True):
            heading("Vista previa del catálogo");show_table(flatten(backend.products()),["id","name","category","stock","unit_cost"])
        with st.container(border=True):
            heading("Vista previa de eventos");show_table(flatten(backend.events(20)),["timestamp","product_id","type","quantity","reason"])
        return
    from inventorykit import InventoryData
    source=st.radio("Tipo de fuente",["Inventario local","CSV","API JSON","DataFrame desde JSON"],horizontal=True)
    with st.container(border=True):
        heading("Configurar conexión",source)
        if source=="Inventario local":
            st.caption("Consulta los productos y eventos a través de la interfaz pública de InventoryKit.")
            if st.button("Usar inventario local",type="primary"):
                st.session_state.pop("external_data",None);st.session_state.pop("external_label",None);st.session_state.ik_notice="Fuente local seleccionada.";st.rerun()
        else:
            kind=st.selectbox("Tipo de registros",["products","events","sales"],format_func=lambda x:{"products":"Productos","events":"Movimientos","sales":"Ventas"}[x],key="source_kind")
            data_preview=None; uploaded=None;records=None;url=None;path=None
            if source=="CSV":
                uploaded=st.file_uploader("Archivo CSV",type=["csv"])
                if uploaded is not None:
                    try:
                        import io
                        data_preview=pd.read_csv(io.BytesIO(uploaded.getvalue()),dtype=str,nrows=8)
                    except Exception as ex: st.warning(f"No se pudo leer la vista previa: {ex}")
            elif source=="API JSON":
                url=st.text_input("URL de la API",placeholder="https://api.ejemplo.com/inventory");path=st.text_input("Ruta de registros JSON · opcional",placeholder="data.items")
            else:
                records=st.text_area("Registros JSON","[]",height=140)
                try:
                    rows=json.loads(records)
                    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows): raise ValueError("Se esperaba una lista de objetos JSON.")
                    data_preview=pd.DataFrame(rows)
                except Exception as ex: st.warning(str(ex))
            fields=["id","name","category","stock","unit_cost","minimum_stock","lead_time_days"] if kind=="products" else ["id","product_id","timestamp","type","quantity","reason","unit_price","unit_cost"]
            mapping={};valid=True
            if data_preview is not None and len(data_preview.columns):
                heading("Vista previa y mapeo","Asigná las columnas originales a los nombres canónicos de InventoryKit.")
                show_table(data_preview.head(8))
                cols=st.columns(2)
                for i,field in enumerate(fields):
                    choices=["—",*data_preview.columns.astype(str).tolist()];default=choices.index(field) if field in choices else 0
                    origin=cols[i%2].selectbox(field,choices,index=default,key=f"source_map_{source}_{kind}_{field}")
                    if origin!="—":
                        if origin in mapping: valid=False
                        mapping[origin]=field
                if not valid:st.warning("Una columna de origen no puede mapearse a dos campos diferentes.")
            else:
                mapping_text=st.text_area("Mapeo de columnas (origen → destino)","{}",help='Ejemplo: {"ProductCode":"product_id"}')
                try:
                    mapping=json.loads(mapping_text)
                    if not isinstance(mapping,dict):raise ValueError("El mapeo debe ser un objeto JSON.")
                except Exception as ex:st.warning(str(ex));valid=False
            adapter={"CSV":"from_csv","API JSON":"from_api","DataFrame desde JSON":"from_dataframe"}[source]
            unavailable=method_pending(InventoryData,adapter)
            if unavailable: st.info(f"{adapter} está pendiente en InventoryData. La vista previa no modifica el inventario.")
            ready=not unavailable and valid and ((source=="CSV" and uploaded is not None) or (source=="API JSON" and bool(url)) or (source=="DataFrame desde JSON" and data_preview is not None))
            if st.button("Cargar fuente",type="primary",disabled=not ready):
                try:
                    with st.spinner("Preparando fuente de datos…"):
                        if source=="CSV":
                            with TemporaryDirectory() as tmp:
                                file=Path(tmp)/"data.csv";file.write_bytes(uploaded.getvalue());result=safe(InventoryData.from_csv,str(file),mapping,kind)
                        elif source=="API JSON":result=safe(InventoryData.from_api,url,mapping,kind,records_path=path or None)
                        else:result=safe(InventoryData.from_dataframe,data_preview,mapping,kind)
                    if result is not MISSING:
                        reader=getattr(result,"get_products" if kind=="products" else "get_events",None)
                        preview=safe(reader,quiet=True) if callable(reader) else MISSING
                        if not isinstance(preview,pd.DataFrame):
                            st.info("La fuente se leyó, pero el adaptador de InventoryKit todavía no devuelve registros utilizables. Se conserva la fuente anterior.")
                        else:
                            st.session_state.external_data=result;st.session_state.external_label=f"{source} · {kind}";st.session_state.ik_notice="Fuente cargada.";st.rerun()
                except Exception as ex:st.warning(str(ex))
    data=st.session_state.get("external_data")
    if data is None and any(method_pending(InventoryData,m) for m in ("from_inventory","from_csv","from_api","from_dataframe")):
        with st.container(border=True):
            heading("Vista de prueba","Muestra sintética de los campos que recibirán las fuentes. No es una importación ni un dataset activo.")
            sample=demo_backend()
            left,right=st.tabs(["Productos de prueba","Eventos de prueba"])
            with left: show_table(flatten(sample.products())[:8],["id","name","category","stock","unit_cost"],height=320)
            with right: show_table(flatten(sample.events(8)),["timestamp","product_id","type","quantity","reason"],height=320)
    if data is not None:
        with st.container(border=True):
            heading("Estado y calidad de la fuente",st.session_state.get("external_label","Fuente externa"))
            a,b=st.columns(2)
            with a:
                if st.button("Validar fuente"):show_table(safe(data.validate))
            with b:
                if st.button("Actualizar API",disabled=not st.session_state.get("external_label","").startswith("API JSON") or method_pending(type(data),"refresh")):
                    safe(data.refresh,allow_none=True)
            tab1,tab2=st.tabs(["Productos","Eventos"])
            with tab1:show_table(safe(data.get_products))
            with tab2:show_table(safe(data.get_events))


def method_pending(owner,name,seen=None):
    """Detect unfinished scaffolding without calling any write operation."""
    seen=set() if seen is None else seen
    marker=(owner,name)
    if marker in seen: return False
    seen.add(marker)
    fn=getattr(owner,name,None)
    if fn is None: return True
    try:
        tree=ast.parse(textwrap.dedent(inspect.getsource(fn)))
        node=next(n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)))
    except (OSError,TypeError,ValueError,SyntaxError,StopIteration):
        return False
    body=[n for n in node.body if not (isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str))]
    if not body or all(isinstance(n,ast.Pass) or isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and n.value.value is Ellipsis or isinstance(n,ast.Return) and (n.value is None or isinstance(n.value,ast.Constant) and n.value.value is None) or isinstance(n,ast.Raise) and isinstance(n.exc,(ast.Name,ast.Call)) and (getattr(n.exc,'id',None)=='NotImplementedError' or isinstance(n.exc,ast.Call) and getattr(n.exc.func,'id',None)=='NotImplementedError') for n in body):
        return True
    for call in ast.walk(node):
        if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Attribute): continue
        base=call.func.value
        if isinstance(base,ast.Name) and base.id in ('self','cls') and hasattr(owner,call.func.attr):
            if method_pending(owner,call.func.attr,seen): return True
    return False


def demo_backend():
    existing=st.session_state.get("ik_demo_session")
    if getattr(existing,"schema_version",None)!=2:
        st.session_state.ik_demo_session=DemoSession()
    return Backend(st.session_state.ik_demo_session,True)

def scroll_on_navigation():
    if not st.session_state.pop("ik_scroll_top",False): return
    # Scroll only on explicit navigation. Do not reset the viewport after edits/filters.
    try:
        from streamlit.components.v1 import html
        html("""<script>try{const w=window.parent,d=w.document;const reset=()=>{const m=d.querySelector('[data-testid=stMain]')||d.querySelector('section.main');if(m)m.scrollTop=0;w.scrollTo(0,0);};reset();w.requestAnimationFrame(reset);}catch(e){}</script>""",height=0,width=0)
    except (ImportError,AttributeError):
        pass


def render_sidebar():
    icons={"Resumen":"▦","Productos":"▤","Movimientos":"⇄","Ajustes y alertas":"◎","Historial":"◷","Consultas avanzadas":"⌕","Ventas y demanda":"↗","Stock y rotación":"↻","Valor y ABC":"◫","Reposición":"＋","Fuentes de datos":"▥"}
    pages=[p for group in PAGES.values() for p in group]
    if st.session_state.get("ik_nav") not in pages: st.session_state.ik_nav="Resumen"
    modes=["Demostración","Inventario real"]
    if st.session_state.get("ik_mode") not in modes: st.session_state.ik_mode="Demostración"
    keys={"GESTIÓN":"ik_menu_gestion_v2","ANÁLISIS":"ik_menu_analisis_v2"}
    for group,items in PAGES.items():
        st.session_state[keys[group]]=st.session_state.ik_nav if st.session_state.ik_nav in items else None
    def on_nav(group):
        selected=st.session_state.get(keys[group])
        if selected in PAGES[group]:
            st.session_state.ik_nav=selected
            st.session_state.ik_scroll_top=True
            st.session_state.pop("ik_query_result",None)
    with st.sidebar:
        st.markdown('<div class="ik-brand"><div class="ik-mark"><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="1.7" stroke-linejoin="round"><path d="M3 7l9-4 9 4v10l-9 4-9-4z M3 7l9 4 9-4 M12 11v10 M7.5 5l9 4"/></svg></div><div><div class="ik-brand-name">InventoryKit</div><div class="ik-brand-sub">Workspace · Ferretería</div></div></div>',unsafe_allow_html=True)
        mode=st.selectbox("Entorno de trabajo",modes,key="ik_mode")
        for group,items in PAGES.items():
            st.radio(group,items,index=None,key=keys[group],format_func=lambda page:f"{icons[page]}  {page}",on_change=on_nav,args=(group,))
        st.divider()
        st.markdown('<div class="ik-footer">INVENTORYKIT · 2026<br>Samsung Innovation Campus</div>',unsafe_allow_html=True)
    page=st.session_state.ik_nav
    group=next(g for g,items in PAGES.items() if page in items)
    return mode,group,page

def render(backend,group,page):
    source=(backend.demo,group,st.session_state.get("ik_mode"))
    previous=st.session_state.get("ik_last_source")
    if previous is not None and (previous[0]!=source[0] or len(previous)<3 or previous[2]!=source[2]):
        for k in ("ik_query_result","ik_historical","movement_pid","edit_pid","adjust_pid","minimum_pid","history_pid","chart_pid","catalog_cat","catalog_page","catalog_search","catalog_status","catalog_inactive","ik_added_product"):
            st.session_state.pop(k,None)
    st.session_state.ik_last_source=source
    if notice:=st.session_state.pop("ik_notice",None): st.toast(notice)
    if group=="ANÁLISIS" and page!="Fuentes de datos" and not backend.demo:
        st.caption("Fuente analítica: "+st.session_state.get("external_label","Inventario local"))
    management={"Resumen":render_overview,"Productos":render_products,"Movimientos":render_movements,"Ajustes y alertas":render_adjustments,"Historial":render_history,"Consultas avanzadas":render_queries}
    analytics={"Ventas y demanda":render_sales,"Stock y rotación":render_stock,"Valor y ABC":render_abc,"Reposición":render_restock}
    if group=="GESTIÓN": management[page](backend)
    elif page=="Fuentes de datos": render_sources(backend)
    else:
        stats=backend.statistics() if backend.demo else HybridStatistics(backend,st.session_state.get("external_data"))
        analytics[page](backend,stats)



def main():
    st.set_page_config(page_title="Inventory Kit | Ferretería",page_icon=None,layout="wide",initial_sidebar_state="expanded")
    st.markdown(CSS,unsafe_allow_html=True)
    mode,group,page=render_sidebar()
    st.session_state.ik_chart_index=0
    scroll_on_navigation()
    if mode=="Demostración":
        try:
            render(demo_backend(),group,page)
        except Exception:
            LOG.exception("Pantalla de demostración %s",page)
            st.error("No se pudo cargar esta pantalla. Las demás pantallas siguen disponibles.")
        return
    try:
        from inventorykit import Inventory
        with Inventory(str(DB)) as inventory:
            render(Backend(inventory,False),group,page)
    except Exception as error:
        LOG.exception("Pantalla %s",page)
        st.error("No se pudo cargar esta pantalla del inventario real. El detalle está en la terminal. Las demás pantallas siguen disponibles.")


if __name__=="__main__":
    main()
