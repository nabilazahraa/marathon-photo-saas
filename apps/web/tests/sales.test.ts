import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { createApiClient } from "../src/lib/api-client.ts";
import { thumbnailPath } from "../src/lib/photo-library.ts";
import {
  MAX_ORDER_PAGE,
  axisAmount,
  bucketLabel,
  bucketSales,
  canRefund,
  columnPath,
  csvCell,
  exportFileName,
  itemsSummary,
  minorToDecimal,
  niceTicks,
  ordersCsvHeader,
  ordersCsvLine,
  ordersQuery,
  parseDay,
  parseSalesFilters,
  percent,
  rangePresets,
  refundPlan,
  salesChart,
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
    // Path helpers from shared libraries, checked against the client's path rule below.
    const helpers = new Set(["thumbnailPath"]);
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
    const id = "00000000-0000-4000-8000-000000000001";
    assert.match(thumbnailPath(id, id), /^\/v1\/[A-Za-z0-9_\-/]+$/);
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

  it("uses clean axis steps and compact labels", () => {
    assert.deepEqual(niceTicks(3000n), [0n, 1000n, 2000n, 3000n, 4000n]);
    assert.deepEqual(niceTicks(0n).at(-1), 10000n);
    assert.equal(axisAmount(250000n), "2,500");
    assert.equal(axisAmount(1250000n), "12.5K");
    assert.equal(axisAmount(300000000n), "3M");
  });

  it("draws columns at most 24px wide, square at the baseline and rounded on top", () => {
    const { buckets } = bucketSales([{ day: "2026-12-01", orders: 1, salesMinor: "3000" }], null, null);
    const chart = salesChart(buckets, "day");
    const [bar] = chart.bars;
    assert.ok(bar && bar.width <= 24);
    const tiny = salesChart(bucketSales([{ day: "2026-12-01", orders: 1, salesMinor: "1" }, { day: "2026-12-02", orders: 1, salesMinor: "100000000" }], null, null).buckets, "day");
    assert.equal(tiny.bars[0]!.height, 2);
    const dense = salesChart(bucketSales([], "2000-01-01", "2100-12-31").buckets, "month");
    assert.ok(dense.bars.at(-1)!.x + dense.bars.at(-1)!.width <= dense.plot.right + 0.01);
    assert.ok(Math.abs(bar.y + bar.height - chart.plot.bottom) < 0.01);
    assert.match(bar.path, /^M[\d.]+ [\d.]+V[\d.]+Q/);
    assert.equal(columnPath(0, 10, 10, 0), "");
    assert.deepEqual(chart.labelled, [0]);
    const many = salesChart(bucketSales([], "2026-11-01", "2026-12-30").buckets, "day");
    assert.ok(many.labelled.length <= 7 && many.labelled.at(-1) === many.bars.length - 1);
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

function renderCharts(summary: Record<string, unknown>): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement, Fragment } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { ProductSplit, SalesOverTime } from "./src/components/SalesCharts.tsx";
    const summary = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(Fragment, null,
      createElement(SalesOverTime, { summary, from: null, to: null, timeZone: "Asia/Karachi" }),
      createElement(ProductSplit, { summary }))));
  `, JSON.stringify(summary)], { cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

const MONEY = {
  currency: "USD",
  paidOrders: 3,
  salesMinor: "4000",
  refundedMinor: "0",
  netMinor: "4000",
  discountMinor: "100",
  averageOrderMinor: "1333",
  photosSold: 3,
  packagesSold: 1,
  photoListMinor: "1500",
  packageListMinor: "2500",
  days: [
    { day: "2026-12-01", orders: 1, salesMinor: "500" },
    { day: "2026-12-03", orders: 2, salesMinor: "3500" },
  ],
};

describe("sales charts", () => {
  it("labels every column and repeats every value in the table view", () => {
    const html = renderCharts(MONEY);
    assert.match(html, /Sales per day/);
    assert.match(html, /<title>3 Dec: USD 35\.00 · 2 paid orders<\/title>/);
    assert.match(html, /<title>2 Dec: USD 0\.00 · 0 paid orders<\/title>/);
    assert.match(html, /role="img" aria-label="Sales per day in USD, 3 periods/);
    assert.match(html, /Best day: 3 Dec, USD 35\.00/);
    assert.match(html, /<td>1 Dec<\/td><td class="num">1<\/td><td class="num">USD 5\.00<\/td>/);
    assert.equal((html.match(/class="sales-bar"/g) ?? []).length, 3);
    assert.match(html, /<strong>3<\/strong> single photos · USD 15\.00/);
    assert.match(html, /aria-label="Single photos 38%, All-photo packages 62%"/);
    assert.match(html, /USD 1\.00 off in total/);
  });

  it("says so when nothing sold", () => {
    const html = renderCharts({ ...MONEY, days: [], photoListMinor: "0", packageListMinor: "0", photosSold: 0, packagesSold: 0 });
    assert.match(html, /No paid orders in this range/);
    assert.match(html, /Nothing sold in this range/);
    assert.doesNotMatch(html, /<svg/);
  });
});
