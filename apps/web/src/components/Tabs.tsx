import type { NavItem } from "../lib/roles.ts";
import { NavLink } from "./NavLink.tsx";

/** The first item is the section root, so it only matches its own page. */
export function Tabs({ items, label }: { items: NavItem[]; label: string }) {
  return (
    <nav aria-label={label}>
      <ul className="tabs">
        {items.map((item, index) => (
          <li key={item.href}>
            <NavLink href={item.href} exact={index === 0}>{item.label}</NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
