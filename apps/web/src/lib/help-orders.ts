import { formatDate, formatMinor } from "../components/format.ts";
import { orderLabel } from "./gallery-shop.ts";
import type { OrderList } from "./orders.ts";
import type { HelpOrder } from "./support-form.ts";

/** P6-063: the runner's orders, newest first, for "which order is it?" in the help form. */
export function helpOrders(list: Pick<OrderList, "orders"> | null | undefined): HelpOrder[] {
  return [...(list?.orders ?? [])]
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
    .map((order) => ({
      reference: order.orderReference,
      label: `${orderLabel(order)}, ${formatMinor(order.totalMinor, order.currency)}, ${formatDate(order.createdAt, "Asia/Karachi")}`,
    }));
}
