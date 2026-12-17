import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { createApiClient } from "../src/lib/api-client.ts";
import {
  BAR_VALUES_MAX,
  HOW_REFUNDS_WORK,
  MAX_ORDER_PAGE,
  barLabel,
  bucketLabel,
  bucketSales,
  canRefund,
  count,
  csvCell,
  dayText,
  exportFileName,
  itemsSummary,
  minorToDecimal,
  minusMoney,
  money,
  ordersCsvHeader,
  ordersCsvLine,
  ordersNote,
  ordersQuery,
  parseDay,
  parseSalesFilters,
  percent,
  periodBars,
  rangePresets,
  rangeWords,
  refundPlan,
  refundPoints,
  salesHref,
  summaryQuery,
  todayIn,
  type SalesOrderDetail,
  type SalesOrderRow,
} from "../src/lib/sales.ts";

// P5-014: organizer sales insights, the order list and the CSV export.
const ROW: SalesOrderRow = {
  id: "50000000-0000-4000-8000-000000000001",
  orderReference: "MP-ABC123",
  status: "paid",
  currency: "USD",
  totalMinor: "3000",
  refundedMinor: "0",
  discountMinor: "0",
  couponName: null,
  couponPercentOff: null,
  createdAt: "2026-12-13T10:00:00Z",
  paidAt: "2026-12-13T10:01:00Z",
  photos: 1,
  packages: 1,
  runner: { bibNumber: "0001", displayName: "Ayesha Khan", email: "runner@example.invalid" },
};
const LINE_A = "60000000-0000-4000-8000-00000000000a";
const LINE_B = "60000000-0000-4000-8000-00000000000b";
const DETAIL: SalesOrderDetail = {
  ...ROW,
  lines: [
    { id: LINE_A, productKind: "single_photo", photoId: "70000000-0000-4000-8000-000000000001", unitPriceMinor: "500", refunded: false },
    { id: LINE_B, productKind: "all_event_photos", photoId: null, unitPriceMinor: "2500", refunded: false },
  ],
  payments: [],
  refunds: [],
};

describe("sales filters", () => {
  it("keeps only real dates, known statuses and bounded search and pages", () => {
    assert.equal(parseDay("2026-02-29"), null);
    assert.equal(parseDay("2028-02-29"), "2028-02-29");
    assert.equal(parseDay("13/12/2026"), null);
    // The API refuses dates outside 2000-2100; far dates once looped the chart forever.
    assert.equal(parseDay("9999-12-31"), null);
    assert.equal(parseDay("1999-12-31"), null);
    assert.equal(parseDay("2100-12-31"), "2100-12-31");
    assert.equal(parseSalesFilters({ to: "9999-12-31" }).to, null);
    assert.deepEqual(parseSalesFilters({ from: "2026-12-01", to: "2026-12-13", status: "unpaid", q: "  ayesha ", page: "3" }), {
      from: "2026-12-01",
      to: "2026-12-13",
      status: "unpaid",
      q: "ayesha",
      page: 3,
    });
    const odd = parseSalesFilters({ from: "2026-12-13", to: "2026-12-01", status: "lost", q: "x".repeat(150), page: "-2" });
    assert.deepEqual([odd.from, odd.to, odd.status, odd.q.length, odd.page], ["2026-12-01", "2026-12-13", "all", 100, 1]);
    assert.equal(parseSalesFilters({ page: "999999" }).page, MAX_ORDER_PAGE);
    assert.equal(parseSalesFilters({ status: ["paid", "unpaid"] }).status, "paid");
    // Pasted spreadsheet cells carry tabs; the API refuses control characters.
    assert.equal(parseSalesFilters({ q: "Ayesha\tKhan\r\n" }).q, "Ayesha Khan");
    assert.equal(parseSalesFilters({ q: "a\u0000b\u007f" }).q, "a b");
  });

  it("builds API queries and page links without empty values", () => {
    const filters = parseSalesFilters({ from: "2026-12-01", q: "50% & co", status: "refunded", page: "2" });
    assert.deepEqual(summaryQuery(filters), { from: "2026-12-01" });
    assert.deepEqual(summaryQuery(parseSalesFilters({})), {});
    assert.deepEqual(ordersQuery(filters), { q: "50% & co", status: "refunded", from: "2026-12-01", limit: "25", offset: "25" });
    assert.deepEqual(ordersQuery(filters, 100, 200), { q: "50% & co", status: "refunded", from: "2026-12-01", limit: "100", offset: "200" });
    assert.equal(salesHref("/s", filters, { page: 1 }), "/s?from=2026-12-01&status=refunded&q=50%25+%26+co");
    assert.equal(salesHref("/s", parseSalesFilters({})), "/s");
  });

  it("calls the sales endpoints through the real API client", async () => {
    // The client refuses a path that carries its own query string (the bug that broke the page
    // on hosted dev): the queries must go in as the client's query argument.
    const seen: string[] = [];
    const client = createApiClient({
      baseUrl: "https://api.example.invalid",
      fetchImpl: async (input) => {
        seen.push(input);
        return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
      },
    });
    const filters = parseSalesFilters({ from: "2026-12-01", q: "50% & co", status: "refunded", page: "2" });
    const event = "00000000-0000-4000-8000-000000000001";
    await client.get(`/v1/organizer/events/${event}/sales/summary`, summaryQuery(filters));
    await client.get(`/v1/organizer/events/${event}/sales/orders`, ordersQuery(filters));
    await client.get(`/v1/organizer/events/${event}/sales/summary`, summaryQuery(parseSalesFilters({})));
    assert.deepEqual(seen, [
      `https://api.example.invalid/v1/organizer/events/${event}/sales/summary?from=2026-12-01`,
      `https://api.example.invalid/v1/organizer/events/${event}/sales/orders?q=50%25+%26+co&status=refunded&from=2026-12-01&limit=25&offset=25`,
      `https://api.example.invalid/v1/organizer/events/${event}/sales/summary`,
    ]);
  });

  it("never builds a sales API path with its own query string", () => {
    // Guards the call sites themselves: a path like `.../sales/orders${ordersQuery(...)}` passes
    // type checks but the API client refuses it at runtime. Every .get/.send/.getBinary call in
    // the sales pages is found; one the test cannot check fails rather than being skipped.
    const root = fileURLToPath(new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/sales/", import.meta.url));
    const files = readdirSync(root, { recursive: true, encoding: "utf8" }).filter((f) => /\.tsx?$/.test(f));
    assert.ok(files.length >= 4);
    // Receivers that are not the API client (FormData, Maps).
    const notApi = new Set(["form", "thumbs", "statusCounts"]);
    // Path helpers from shared libraries. None today: thumbnails come through thumbnailUrls
    // (P6-014), which is not a client call in these pages.
    const helpers = new Set<string>();
    const paths: string[] = [];
    for (const file of files) {
      const source = readFileSync(join(root, file), "utf8");
      for (const match of source.matchAll(/([A-Za-z_$][\w$]*\(\)\)|[A-Za-z_$][\w$]*)\s*[?!]?\.\s*(get|send|getBinary)\b\s*(?=[<(])/g)) {
        const receiver = match[1]!;
        const where = `${file}: ${receiver}.${match[2]}`;
        if (notApi.has(receiver)) continue;
        assert.ok(receiver === "client" || receiver === "staffClient())", `unknown receiver, ${where}`);
        // Skip generic type arguments, nested ones included.
        let i = match.index! + match[0].length;
        if (source[i] === "<") {
          for (let depth = 0; i < source.length; i++) {
            if (source[i] === "<") depth++;
            else if (source[i] === ">" && --depth === 0) break;
          }
          i++;
        }
        assert.equal(source[i], "(", where);
        let rest = source.slice(i + 1).trimStart();
        if (match[2] === "send") {
          const method = /^"[A-Z]+",\s*/.exec(rest);
          assert.ok(method, `send without a literal method, ${where}`);
          rest = rest.slice(method[0].length);
        }
        const literal = /^(`[^`]*`|"[^"]*")/.exec(rest);
        const helper = /^([A-Za-z_$][\w$]*)\(/.exec(rest);
        let after: string;
        if (literal) {
          // No literal "?", and only ids are interpolated (`${eventId}`, `${event.id}`): a value
          // such as `${qs}` or `${ordersQuery(...)}` could carry a query string.
          assert.ok(!literal[1]!.includes("?"), `${where} ${literal[1]}`);
          for (const part of literal[1]!.matchAll(/\$\{([^}]*)\}/g)) {
            assert.match(part[1]!.trim(), /^(?:[a-z][A-Za-z]*Id|[a-z][A-Za-z]*\.id)$/, `${where} ${literal[1]}`);
          }
          paths.push(literal[1]!);
          after = rest.slice(literal[0].length);
        } else {
          assert.ok(helper && helpers.has(helper[1]!), `path is neither a literal nor a known helper, ${where}`);
          // Skip the helper's own arguments.
          let j = helper[0].length;
          for (let depth = 1; j < rest.length && depth > 0; j++) {
            if (rest[j] === "(") depth++;
            else if (rest[j] === ")") depth--;
          }
          after = rest.slice(j);
        }
        // Nothing may be joined onto the path (`...` + qs): the path argument ends here.
        assert.match(after, /^\s*[,)]/, `path argument continues, ${where}`);
      }
    }
    assert.ok(paths.some((path) => path.includes("/sales/orders")));
    assert.ok(paths.some((path) => path.includes("/refunds")));
  });

  it("works out today and quick ranges in the event's time zone", () => {
    const now = new Date("2026-12-13T21:30:00Z");
    assert.equal(todayIn("Asia/Karachi", now), "2026-12-14");
    assert.equal(todayIn("America/New_York", now), "2026-12-13");
    assert.equal(todayIn("Not/AZone", now), "2026-12-13");
    const [week, month] = rangePresets("2026-12-14");
    assert.deepEqual([week!.from, week!.to, month!.from], ["2026-12-08", "2026-12-14", "2026-11-15"]);
  });
});

describe("sales over time", () => {
  it("fills empty days so the time axis is even", () => {
    const { size, buckets } = bucketSales(
      [
        { day: "2026-12-03", orders: 2, salesMinor: "1000" },
        { day: "2026-12-01", orders: 1, salesMinor: "500" },
      ],
      null,
      null,
    );
    assert.equal(size, "day");
    assert.deepEqual(
      buckets.map((b) => [b.start, b.orders, b.salesMinor]),
      [
        ["2026-12-01", 1, 500n],
        ["2026-12-02", 0, 0n],
        ["2026-12-03", 2, 1000n],
      ],
    );
    assert.deepEqual(bucketSales([], null, null).buckets, []);
    // Whatever reaches it, the chart stops: no endless loop past year 9999.
    assert.equal(bucketSales([], "9999-12-01", "9999-12-31").buckets.length, 31);
    assert.ok(bucketSales([], "0001-01-01", "9999-12-31").buckets.length <= 1300);
    assert.deepEqual(bucketSales([], "+010000-01", "+010000-02").buckets, []);
    for (const [from, to] of [["2026-13-45", "2026-14-01"], ["2026-00-00", "2026-12-31"], ["0000-00-00", "9999-99-99"]]) {
      assert.deepEqual(bucketSales([], from!, to!).buckets, [], `${from}..${to}`);
    }
    assert.equal(bucketSales([{ day: "2026-99-99", orders: 1, salesMinor: "5" }], "2026-12-01", "2026-12-02").buckets[0]!.orders, 0);
  });

  it("groups long ranges by week (from Monday) or month", () => {
    const days = [
      { day: "2026-09-02", orders: 1, salesMinor: "100" },
      { day: "2026-09-06", orders: 1, salesMinor: "200" },
      { day: "2026-09-07", orders: 1, salesMinor: "300" },
    ];
    const weekly = bucketSales(days, "2026-09-01", "2026-12-01");
    assert.equal(weekly.size, "week");
    assert.deepEqual([weekly.buckets[0]!.start, weekly.buckets[0]!.salesMinor], ["2026-08-31", 300n]);
    assert.deepEqual([weekly.buckets[1]!.start, weekly.buckets[1]!.salesMinor], ["2026-09-07", 300n]);
    assert.equal(bucketLabel(weekly.buckets[0]!, "week"), "31 Aug – 6 Sep");
    const monthly = bucketSales(days, "2025-01-01", "2026-12-31");
    assert.equal(monthly.size, "month");
    assert.equal(monthly.buckets.length, 24);
    assert.equal(monthly.buckets.find((b) => b.start === "2026-09-01")!.salesMinor, 600n);
    assert.equal(bucketLabel({ start: "2026-09-01", end: "2026-09-30" }, "month"), "Sep 2026");
    assert.equal(bucketLabel({ start: "2026-12-13", end: "2026-12-13" }, "day"), "13 Dec");
  });

  it("reports shares only when there is a whole", () => {
    assert.equal(percent(1, 3), 33);
    assert.equal(percent(5n, 0n), null);
  });
});

describe("orders CSV", () => {
  it("quotes every cell and keeps formulas as text", () => {
    assert.equal(csvCell('say "hi"'), '"say ""hi"""');
    assert.equal(csvCell("=HYPERLINK(1)"), `"'=HYPERLINK(1)"`);
    for (const start of ["+", "-", "@", "\t", "\r", "|", " =", "\uFF1D"]) assert.equal(csvCell(`${start}x`).startsWith(`"'`), true);
    assert.equal(csvCell("Ayesha"), '"Ayesha"');
    assert.equal(csvCell(null), '""');
    assert.equal(csvCell(3), '"3"');
    assert.equal(minorToDecimal("5"), "0.05");
    assert.equal(minorToDecimal("123456"), "1234.56");
  });

  it("includes the email column only for owners and admins", () => {
    assert.match(ordersCsvHeader(true), /"Runner email"/);
    assert.doesNotMatch(ordersCsvHeader(false), /email/i);
    const owner = ordersCsvLine(ROW, true);
    assert.match(owner, /"runner@example\.invalid"/);
    assert.match(owner, /"30\.00","0\.00","0\.00",""$/);
    assert.match(ordersCsvLine({ ...ROW, createdAt: "2026-12-13T15:00:00+05:00" }, false), /"2026-12-13T10:00:00\.000Z"/);
    assert.doesNotMatch(ordersCsvLine(ROW, false), /example\.invalid/);
    assert.equal(ordersCsvHeader(false).split(",").length, ordersCsvLine(ROW, false).split(",").length);
    const hostile = ordersCsvLine({ ...ROW, runner: { ...ROW.runner, displayName: "=cmd|' /C calc'!A0" } }, false);
    assert.match(hostile, /"'=cmd\|' \/C calc'!A0"/);
  });

  it("names the file with safe characters only", () => {
    assert.equal(exportFileName("city-run", { from: "2026-12-01", to: null }, "2026-12-13"), "orders-city-run-2026-12-01-to-2026-12-13.csv");
    assert.equal(exportFileName('a"b/../c', { from: null, to: null }, "2026-12-13"), "orders-abc-2026-12-13.csv");
    assert.equal(exportFileName("", { from: null, to: null }, "2026-12-13"), "orders-event-2026-12-13.csv");
  });
});

describe("refund confirmation", () => {
  it("prices the chosen lines, or every open line", () => {
    assert.deepEqual(refundPlan(DETAIL, "selected", [LINE_A]), { kind: "selected", lineIds: [LINE_A], amountMinor: "500" });
    assert.deepEqual(refundPlan(DETAIL, "all", []), { kind: "all", lineIds: [LINE_A, LINE_B], amountMinor: "3000" });
    assert.equal(refundPlan(DETAIL, "selected", []), null);
    assert.equal(refundPlan(DETAIL, "selected", ["70000000-0000-4000-8000-0000000000ff"]), null);
    assert.equal(refundPlan(DETAIL, "everything", [LINE_A]), null);
    const partly = { ...DETAIL, status: "partially_refunded", lines: [{ ...DETAIL.lines[0]!, refunded: true }, DETAIL.lines[1]!] };
    assert.deepEqual(refundPlan(partly, "all", []), { kind: "all", lineIds: [LINE_B], amountMinor: "2500" });
    assert.equal(refundPlan(partly, "selected", [LINE_A]), null);
  });

  it("refunds a coupon order whole for what was paid, and never a free or unpaid one", () => {
    const coupon = { ...DETAIL, couponName: "Finishers", couponPercentOff: 20, totalMinor: "2400", discountMinor: "600" };
    assert.deepEqual(refundPlan(coupon, "all", []), { kind: "all", lineIds: [LINE_A, LINE_B], amountMinor: "2400" });
    assert.equal(refundPlan(coupon, "selected", [LINE_A]), null);
    assert.equal(canRefund({ ...coupon, totalMinor: "0" }), false);
    assert.equal(refundPlan({ ...DETAIL, status: "pending" }, "all", []), null);
    assert.equal(refundPlan({ ...DETAIL, status: "refunded" }, "all", []), null);
  });

  it("summarizes an order's items", () => {
    assert.equal(itemsSummary({ photos: 2, packages: 1 }), "2 photos, 1 package");
    assert.equal(itemsSummary({ photos: 0, packages: 0 }), "—");
  });
});


// P6-030: the sales page and one order, rebuilt from the approved round 26 boards
// (StaffEventSales-fh4i, StaffEventSalesOrder-dvec, StaffEventSalesStates-8xec). Same reads, role
// gate, server actions, refund form and export; figures only from the API.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]/sales";
const salesPage = read(`${DIR}/page.tsx`);
const orderPage = read(`${DIR}/orders/[orderId]/page.tsx`);
const figures = read(`${DIR}/SalesFigures.tsx`);
const salesCss = read(`${DIR}/sales.css`);
const actions = read(`${DIR}/actions.ts`);
const squash = (text: string) => text.replace(/\s+/g, " ");

const MONEY = {
  currency: "USD",
  paidOrders: 3,
  salesMinor: "400000",
  refundedMinor: "2500",
  netMinor: "397500",
  discountMinor: "100",
  averageOrderMinor: "133333",
  photosSold: 3,
  packagesSold: 1,
  photoListMinor: "1500",
  packageListMinor: "2500",
  days: [
    { day: "2026-12-01", orders: 1, salesMinor: "500" },
    { day: "2026-12-03", orders: 1052, salesMinor: "399500" },
  ],
};
const COUPONS = [
  { couponId: "c1", name: "Finishers", percentOff: 20, currency: "USD", paidOrders: 2, discountMinor: "100", salesMinor: "2000" },
  { couponId: "c2", name: "Other money", percentOff: 10, currency: "PKR", paidOrders: 1, discountMinor: "10", salesMinor: "90" },
];

function renderMoney(summary: Record<string, unknown>, from: string | null = null, to: string | null = null): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { MoneySection } from "./src/app/dashboard/o/[orgId]/events/[eventId]/sales/SalesFigures.tsx";
    const [summary, coupons, from, to] = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(MoneySection, { summary, coupons, from, to })));
  `, JSON.stringify([summary, COUPONS, from, to])], { cwd: WEB, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("round 26 helpers (P6-030)", () => {
  it("writes money with thousands commas, deductions with a minus, and counts", () => {
    assert.equal(money("94800000", "PKR"), "PKR 948,000");
    assert.equal(money(12345n, "USD"), "USD 123.45");
    assert.equal(minusMoney("2500000", "PKR"), "−PKR 25,000");
    assert.equal(minusMoney("0", "PKR"), "PKR 0");
    assert.equal(count(1421), "1,421");
    assert.equal(count(-3), "0");
  });

  it("says the range and the orders' range in words", () => {
    assert.equal(dayText("2026-12-01"), "1 Dec 2026");
    assert.equal(rangeWords({ from: null, to: null }), "All time");
    assert.equal(rangeWords({ from: "2026-12-11", to: "2026-12-17" }), "11 Dec 2026 to 17 Dec 2026");
    assert.equal(rangeWords({ from: "2026-12-11", to: null }), "11 Dec 2026 to today");
    assert.equal(rangeWords({ from: null, to: "2026-12-17" }), "The first sale to 17 Dec 2026");
    assert.equal(
      ordersNote({ from: null, to: null, q: "" }),
      "Placed at any time, newest first. Open an order to see what was bought and its payments, and to refund it.",
    );
    assert.match(ordersNote({ from: "2026-12-11", to: "2026-12-17", q: "Sara 9999" }), /^Placed from 11 Dec 2026 to 17 Dec 2026 matching “Sara 9999”, newest first\./);
  });

  it("draws one bar per period against the highest, and names weeks by their Monday", () => {
    const few = periodBars(MONEY.days, null, null);
    assert.equal(few.size, "day");
    assert.deepEqual(few.bars.map((bar) => [bar.label, bar.height, bar.orders]), [["1 Dec", "1.0%", 1], ["2 Dec", "0.0%", 0], ["3 Dec", "100.0%", 1052]]);
    assert.equal(few.many, false);
    assert.equal(few.highest?.label, "3 Dec");
    const month = periodBars(MONEY.days, "2026-11-18", "2026-12-17");
    assert.equal(month.bars.length, 30);
    assert.equal(month.many, true);
    assert.equal(BAR_VALUES_MAX, 7);
    assert.equal(periodBars([], "2026-12-11", "2026-12-17").many, false);
    assert.equal(periodBars([], "2026-12-10", "2026-12-17").many, true);
    const weeks = periodBars(MONEY.days, "2026-09-14", "2026-12-17");
    assert.equal(weeks.size, "week");
    assert.equal(weeks.bars[0]!.label, "Week of 14 Sep");
    assert.equal(barLabel({ start: "2026-08-31", end: "2026-09-06" }, "week"), "Week of 31 Aug");
    assert.equal(barLabel({ start: "2026-09-01", end: "2026-09-30" }, "month"), "Sep 2026");
    assert.equal(periodBars([{ day: "2026-12-01", orders: 1, salesMinor: "0" }], null, null).highest, null);
    assert.deepEqual(periodBars([], null, null).bars, []);
  });

  it("says what a refund does as the API does it, and never works out a fee", () => {
    const points = refundPoints({ couponName: null, currency: "PKR" }, { amountMinor: "100000" });
    assert.deepEqual(points, [
      "The runner loses access to what these lines bought once the payment provider confirms the refund.",
      "Your balance goes down by PKR 1,000 once the provider confirms it. Until then, that amount is held back from payouts.",
      "This can’t be undone.",
    ]);
    const coupon = refundPoints({ couponName: "Finishers", currency: "PKR" }, { amountMinor: "240000" });
    assert.equal(coupon[0], "This order used a coupon, so it is refunded in full, for what was paid.");
    assert.match(coupon[2]!, /PKR 2,400/);
    for (const text of [...points, ...coupon, ...HOW_REFUNDS_WORK.flat()]) {
      assert.doesNotMatch(text, /20%|80%|fee|fotosho returns/i, text);
    }
    assert.deepEqual(HOW_REFUNDS_WORK.map(([term]) => term), [
      "Each line at what was paid",
      "Coupon orders in full",
      "Confirmed by the payment provider",
      "Your balance",
      "Can’t be undone",
    ]);
  });
});

describe("sales figures (round 26)", () => {
  it("runs the ledger from what runners paid to net sales, with no fee or 'Yours' amount", () => {
    const html = renderMoney(MONEY);
    assert.match(html, /In USD/);
    assert.match(html, /<dt>Paid by runners, 3 orders<\/dt><dd>USD 4,000<\/dd>/);
    assert.match(html, /<dt>Refunded<\/dt><dd>−USD 25<\/dd>/);
    assert.match(html, /class="hm-sales-terms__total"><dt>Net sales<\/dt><dd>USD 3,975<\/dd>/);
    assert.doesNotMatch(html, /Yours|Fotosho’s fee, 20%|tag--new|>New</);
    // The rule in words, as the round 16 overview says it.
    assert.match(squash(html), /Fotosho’s fee is 20% of each sale, on what the runner paid after any coupon; a refund returns its fee\. The amounts here are sales before the fee\./);
    assert.match(html, /<dt>Paid orders<\/dt><dd>3<\/dd>/);
    assert.match(html, /<dt>Average order<\/dt><dd>USD 1,333.33<\/dd>/);
    assert.match(html, /<dt>Coupon discounts<\/dt><dd>USD 1<\/dd>/);
  });

  it("prints each bar's value up to seven bars, and only the highest past that", () => {
    const few = renderMoney(MONEY);
    assert.match(few, /Sales per day, in USD<span>What runners paid, before refunds\.<\/span>/);
    assert.match(few, /<span class="hm-sales-bars__v">USD 3,995<\/span>/);
    assert.match(few, /--v:100\.0%/);
    assert.match(few, /<span class="hm-sales-bars__o">1,052 orders<\/span>/);
    assert.doesNotMatch(few, /hm-sales-bars--many|Highest:/);
    const many = renderMoney(MONEY, "2026-11-18", "2026-12-17");
    assert.match(many, /class="hm-sales-bars hm-sales-bars--many"/);
    assert.match(many, /<span class="visually-hidden">USD 0<\/span>/);
    assert.doesNotMatch(many, /hm-sales-bars__v/);
    assert.match(many, /<p class="hm-sales-bars__axis" aria-hidden="true"><span>18 Nov<\/span><span>17 Dec<\/span><\/p>/);
    assert.match(many, /Highest: 3 Dec, USD 3,995 from 1,052 orders\./);
  });

  it("shows what sold at list price and the coupons in this currency only", () => {
    const html = renderMoney(MONEY);
    assert.match(html, /aria-label="Single photos 38%, all-photo packages 62%"/);
    assert.match(html, /Single photos, 3 sold<\/dt><dd>USD 15, 38%<\/dd>/);
    assert.match(html, /All-photo packages, 1 sold<\/dt><dd>USD 25, 62%<\/dd>/);
    assert.match(html, /At list price, before coupon discounts\./);
    assert.match(html, /Finishers <span class="hm-sales-muted">20% off<\/span>/);
    assert.doesNotMatch(html, /Other money/);
  });

  it("says so when nothing sold or no coupon was used", () => {
    const html = renderMoney({ ...MONEY, days: [], photoListMinor: "0", packageListMinor: "0", currency: "EUR" });
    assert.match(html, /No paid orders in this range\./);
    assert.match(html, /Nothing sold in this range\./);
    assert.match(html, /No paid orders used a coupon in this range\./);
    assert.doesNotMatch(html, /<ol/);
  });
});

describe("sales page (round 26)", () => {
  it("keeps the billing gate, the four reads, the selling form and the export", () => {
    assert.match(salesPage, /requireEvent\(orgId, eventId, "billing"\)/);
    for (const path of ["/sales/summary`, summaryQuery(filters)", "/sales/orders`, ordersQuery(filters)", "/payments`)", "/pricing`).catch(() => null)"]) {
      assert.ok(salesPage.includes(path), path);
    }
    assert.match(salesPage, /<form className="hm-sales-sellon" action=\{setSelling\}>/);
    for (const field of ['name="organizationId"', 'name="eventId"', 'name="enabled" value="false"', 'name="enabled" value="true"']) {
      assert.ok(salesPage.includes(field), field);
    }
    assert.match(salesPage, /disabled=\{!selling\.providerReady\}/);
    assert.match(salesPage, /\{page\.total > 0 \? \(\s*<a className="hm-sales-btn" href=\{exportHref\} download>/);
    assert.match(salesPage, /const showEmail = org\.role === "owner" \|\| org\.role === "admin";/);
    assert.match(salesPage, /order\.runner\.email \? `, \$\{order\.runner\.email\}` : ""/);
  });

  it("has one lime button, the strip, one range for both sections and the orders in a scroll pane", () => {
    assert.equal((salesPage.match(/hm-btn--primary/g) ?? []).length, 1);
    assert.match(salesPage, /Turn selling on/);
    assert.match(salesPage, /className="hm-sales-btn">Turn selling off/);
    const text = squash(salesPage);
    assert.match(text, /Runners pay fotosho, and each sale is added to your balance\. We pay you out by bank transfer\./);
    assert.match(text, /Runners can’t start new purchases for this event\./);
    assert.match(text, /The range sets both the sales and the orders below\. \{rangeWords\(filters\)\}, in \{timeZone\}\./);
    assert.match(salesPage, /aria-current=\{current \? "page" : undefined\}/);
    assert.match(salesPage, /role="search" aria-label="Find and filter orders"/);
    assert.match(salesPage, /<span>Find an order<\/span>/);
    assert.match(salesPage, /className="hm-sales-pane" tabIndex=\{0\} role="region" aria-label="Orders, scrolls"/);
    assert.match(text, /Orders \{count\(firstShown\)\} to \{count\(lastShown\)\} of \{count\(page\.total\)\}/);
    for (const state of ["No paid orders in this range yet", "Try a longer range, or All time.", "This page is past the last order", "No orders match this search", "Check the name, bib or order number.", "No orders yet", "Orders show here once runners start buying.", "No orders placed in this range."]) {
      assert.ok(salesPage.includes(state), state);
    }
  });

  it("leaves out what the API does not compute and the old Platform usage line", () => {
    for (const source of [salesPage, figures, orderPage]) {
      assert.doesNotMatch(source, /Yours so far|tag--new|Platform usage|acceptedPhotos|80%/);
      assert.doesNotMatch(source, /After its 20%|after fotosho’s 20%/i);
    }
  });
});

describe("one order (round 26)", () => {
  it("keeps the refund form, its fields and the action that sends them", () => {
    assert.match(orderPage, /<form action=\{requestRefund\} className="hm-sales-psave">/);
    for (const field of ['name="organizationId" value={org.id}', 'name="eventId" value={event.id}', 'name="orderId" value={order.id}', 'name="scope" value={plan.kind}', 'name="orderItemId" value={id}']) {
      assert.ok(orderPage.includes(field), field);
    }
    assert.match(orderPage, /requireEvent\(orgId, eventId, "billing"\)/);
    // The action still sends the confirmed lines, for "all" too.
    assert.match(actions, /if \(scope === "all"\) body = items\.length > 0 \? \{ orderItemIds: items \} : \{\};/);
    assert.match(actions, /send\("POST", `\/v1\/organizer\/events\/\$\{eventId\}\/orders\/\$\{orderId\}\/refunds`, \{ body \}\)/);
  });

  it("confirms above the lines with what the runner loses and the balance, and locks the ticks", () => {
    const confirm = orderPage.indexOf('className="hm-sales-rconf"');
    const lines = orderPage.indexOf('id="lines-title"');
    assert.ok(confirm > 0 && lines > confirm);
    assert.match(orderPage, /Refund \{money\(plan\.amountMinor, order\.currency\)\}\?/);
    assert.match(orderPage, /refundPoints\(order, plan\)/);
    assert.match(orderPage, /disabled=\{line\.refunded \|\| Boolean\(plan\)\}/);
    assert.match(orderPage, /defaultChecked=\{plan \? ticked : many\(query, "line"\)\.includes\(line\.id\)\}/);
    assert.match(orderPage, /Confirm or cancel the refund above to change which lines are ticked\./);
    // While confirming, no refund buttons under the lines.
    assert.match(squash(orderPage), /\{plan \? \( <p className="hm-sales-note">Confirm or cancel[^]*?\) : refundable \?/);
  });

  it("shows thumbnails and the email only as before, and the side panel", () => {
    assert.match(orderPage, /const thumbs = owner\s*\? await thumbnailUrls/);
    assert.match(orderPage, /\{order\.runner\.email \? \(/);
    assert.match(orderPage, /How refunds work/);
    assert.match(orderPage, /HOW_REFUNDS_WORK\.map/);
    assert.match(orderPage, /This order can’t be refunded: a coupon made it free, so no payment was taken\./);
    assert.match(orderPage, /A failed refund’s lines can be refunded again\./);
  });
});

describe("sales styles (round 26)", () => {
  it("uses only .hm selectors, tokens and no transitions or animation", () => {
    const plain = salesCss.replace(/\/\*[\s\S]*?\*\//g, "");
    const allowed = /^(\.hm\b|\.hm-)/;
    for (const block of plain.split("}")) {
      const head = block.slice(0, block.lastIndexOf("{")).replace(/@media[^{]*\{/g, "").trim();
      if (!head) continue;
      // Split on commas outside brackets, so :is(h2, h3) stays whole.
      const parts: string[] = [];
      let depth = 0;
      let current = "";
      for (const char of head) {
        if (char === "(") depth++;
        if (char === ")") depth--;
        if (char === "," && depth === 0) {
          parts.push(current);
          current = "";
        } else current += char;
      }
      parts.push(current);
      for (const selector of parts.map((s) => s.trim()).filter(Boolean)) assert.match(selector, allowed, selector);
    }
    assert.doesNotMatch(plain, /transition:(?!\s*none;)/);
    assert.doesNotMatch(plain, /animation|@keyframes/);
    assert.doesNotMatch(plain, /#[0-9a-f]{3,8}\b|rgb\(|oklch\(/i);
    assert.match(plain, /\.hm \.hm-sales-oline__tick \{[^}]*min-width: 44px; min-height: 44px;/);
  });
});
