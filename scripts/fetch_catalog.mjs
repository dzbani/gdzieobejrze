// Pobiera z JustWatch (Polska) wszystkie filmy i seriale dostępne w abonamencie
// na Netflix, Prime Video, Disney+, HBO Max, Canal+ i SkyShowtime oraz TOP 10 popularności.
// Wynik: <DATA_DIR>/catalog.json, toplist.json (TOP 10 ogółem) i toplist_pkg.json (TOP każdej platformy)
// DATA_DIR = zmienna środowiskowa albo folder .cache w repozytorium.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DATA_DIR = process.env.DATA_DIR || path.join(ROOT, ".cache");
fs.mkdirSync(DATA_DIR, { recursive: true });

const API = "https://apis.justwatch.com/graphql";
const PKGS = { nfx: "Netflix", prv: "Prime Video", dnp: "Disney+", mxx: "HBO Max", cpr: "Canal+", sst: "SkyShowtime" };
const YEAR_MAX = new Date().getFullYear();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// błędy jako adnotacje GitHub Actions (widoczne publicznie, bez logowania)
function fail(e) {
  console.log("::error title=Pobranie katalogu::" + String((e && e.message) || e).replace(/\s+/g, " ").slice(0, 600));
  process.exit(1);
}
process.on("uncaughtException", fail);
process.on("unhandledRejection", fail);

async function gql(query, variables, tries = 5) {
  let last = "";
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(API, {
        method: "POST",
        headers: { "content-type": "application/json", "user-agent": "Mozilla/5.0 (GdzieObejrze catalog update)" },
        body: JSON.stringify({ query, variables }),
      });
      const t = await r.text();
      if (r.status === 429 || r.status >= 500) { last = r.status + " " + t.slice(0, 200); await sleep(3000 * (i + 1)); continue; }
      if (!r.ok) throw new Error(r.status + " " + t.slice(0, 300));
      const j = JSON.parse(t);
      if (j.errors && !j.data) throw new Error(JSON.stringify(j.errors).slice(0, 400));
      return j;
    } catch (e) {
      last = String(e.message || e);
      if (i === tries - 1) throw e;
      await sleep(2000 * (i + 1));
    }
  }
  throw new Error("brak odpowiedzi z JustWatch: " + last);
}

const Q = `query Q($country: Country!, $language: Language!, $first: Int!, $after: String, $filter: TitleFilter) {
  popularTitles(country: $country, first: $first, after: $after, filter: $filter, sortBy: POPULAR) {
    totalCount
    pageInfo { endCursor hasNextPage }
    edges { node {
      id objectType objectId
      content(country: $country, language: $language) {
        title originalTitle originalReleaseYear runtime
        genres { shortName translation(language: $language) }
        externalIds { imdbId }
        scoring { imdbScore imdbVotes }
        productionCountries
        credits { role name }
      }
      offers(country: $country, platform: WEB, filter: { monetizationTypes: [FLATRATE] }) {
        standardWebURL package { shortName }
      }
    } }
  }
}`;

// zakresy lat — drobniejsze dla gęstych lat, żeby nie dochodzić do limitów paginacji
const RANGES = [];
for (let y = 1940; y <= 1999; y += 10) RANGES.push([y, y + 9]);
for (let y = 2000; y <= YEAR_MAX; y++) RANGES.push([y, y]);

const out = {};
let mismatches = 0;
for (const pkg of Object.keys(PKGS)) {
  let pkgTotal = 0;
  for (const [a, b] of RANGES) {
    let after = null, got = 0, total = null;
    while (true) {
      const j = await gql(Q, {
        country: "PL", language: "pl", first: 100, after,
        filter: { packages: [pkg], monetizationTypes: ["FLATRATE"], releaseYear: { min: a, max: b } },
      });
      const pt = j.data.popularTitles;
      total = pt.totalCount;
      for (const e of pt.edges) {
        const n = e.node;
        (out[n.id] ||= { node: n, pkgs: [] });
        if (!out[n.id].pkgs.includes(pkg)) out[n.id].pkgs.push(pkg);
        got++;
      }
      if (!pt.pageInfo.hasNextPage || !pt.edges.length) break;
      after = pt.pageInfo.endCursor;
      await sleep(250);
    }
    pkgTotal += got;
    if (total !== got) { mismatches++; console.log("NIEZGODNOŚĆ", pkg, a, b, total, got); }
    await sleep(200);
  }
  console.log(pkg, PKGS[pkg], "pobrano wpisów:", pkgTotal, "unikalnych dotąd:", Object.keys(out).length);
}
// do wyszukiwarki starczą 3 osoby reżyserujące i pierwsza dziesiątka obsady (scripts/people.py)
for (const e of Object.values(out)) {
  const seen = new Set(), left = { DIRECTOR: 3, ACTOR: 10 };
  e.node.content.credits = (e.node.content.credits || []).filter((p) =>
    !seen.has(p.role + p.name) && seen.add(p.role + p.name) && left[p.role]-- > 0);
}
fs.writeFileSync(path.join(DATA_DIR, "catalog.json"), JSON.stringify(Object.values(out)));
console.log("zapisano", Object.keys(out).length, "tytułów; niezgodności:", mismatches);

// TOP 10 popularności w Polsce — filmy i seriale z 6 platform
const QT = `query Q($country: Country!, $language: Language!, $filter: TitleFilter) {
  popularTitles(country: $country, first: 10, filter: $filter, sortBy: POPULAR) {
    edges { node { id content(country: $country, language: $language) { title } } }
  }
}`;
const top = {};
for (const t of ["MOVIE", "SHOW"]) {
  const j = await gql(QT, { country: "PL", language: "pl",
    filter: { packages: Object.keys(PKGS), monetizationTypes: ["FLATRATE"], objectTypes: [t] } });
  j.data.popularTitles.edges.forEach((e, i) => { top[e.node.id] = i + 1; });
  console.log("TOP", t, j.data.popularTitles.edges.map((e, i) => `${i + 1}. ${e.node.content.title}`).join(" | "));
}
fs.writeFileSync(path.join(DATA_DIR, "toplist.json"), JSON.stringify(top));

// TOP 10 każdej platformy osobno (filmy i seriale); pobieramy 15, bo część pozycji
// może wypaść z katalogu (np. rok spoza zakresu) — strona pokazuje pierwsze 10 obecnych
const topPkg = {};
for (const pkg of Object.keys(PKGS)) {
  topPkg[pkg] = {};
  for (const t of ["MOVIE", "SHOW"]) {
    const j = await gql(QT.replace("first: 10", "first: 15"), { country: "PL", language: "pl",
      filter: { packages: [pkg], monetizationTypes: ["FLATRATE"], objectTypes: [t] } });
    j.data.popularTitles.edges.forEach((e, i) => { topPkg[pkg][e.node.id] = i + 1; });
    console.log("TOP", PKGS[pkg], t, j.data.popularTitles.edges.slice(0, 10).map((e, i) => `${i + 1}. ${e.node.content.title}`).join(" | "));
    await sleep(300);
  }
}
fs.writeFileSync(path.join(DATA_DIR, "toplist_pkg.json"), JSON.stringify(topPkg));
