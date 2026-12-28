/** The people who run Fotosho, shown on /about (P6-053, details given by the user on 29 December 2026). */
export interface Founder {
  readonly name: string;
  readonly role: string;
  readonly email: string;
  readonly linkedin: string;
  readonly photo: string;
}

export const FOUNDERS: readonly Founder[] = [
  { name: "Nabila Zahra", role: "Co-founder", email: "nabila@fotosho.co", linkedin: "https://www.linkedin.com/in/nabilazahra17/", photo: "/img/team/nabila.jpg" },
  { name: "Shaheer Tariq", role: "Co-founder", email: "shaheer@fotosho.co", linkedin: "https://www.linkedin.com/in/shaheertariq01/", photo: "/img/team/shaheer.jpg" },
];
