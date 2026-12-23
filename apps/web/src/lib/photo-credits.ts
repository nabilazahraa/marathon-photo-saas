/**
 * P6-052: every photo on the site that needs a credit, shown on /photo-credits. All are from
 * Wikimedia Commons under Creative Commons licences, which ask for the author, the source, the
 * licence and a note of changes. `files` are the copies in public/ made from each photo; the tests
 * check that every image a page shows is listed here or comes from Unsplash or Pexels.
 */
export interface CreditedPhoto {
  title: string;
  author: string;
  source: string;
  licence: { name: string; url: string };
  changes: string;
  thumb: string;
  files: readonly string[];
  pages: readonly { name: string; href: string }[];
}

const HOME = { name: "Home", href: "/" };

export const CC_PHOTOS: readonly CreditedPhoto[] = [
  {
    title: "Human running gait, terminal swing to heel strike",
    author: "Petar Milošević",
    source: "https://commons.wikimedia.org/wiki/File:Human_running_gait_-_terminal_swing_to_heel_strike_(runner_with_Asics_Metaspeed_Edge_Paris_-_2024_Ljubljana_Marathon).jpg",
    licence: { name: "CC BY-SA 4.0", url: "https://creativecommons.org/licenses/by-sa/4.0/" },
    changes: "Cropped, and tinted at the top of the homepage.",
    thumb: "/img/home/pick-3.jpg",
    files: ["/img/home/hero-stride.jpg", "/img/home/pick-3.jpg"],
    pages: [HOME],
  },
  {
    title: "Runners along the Seine in the 2007 Paris Marathon",
    author: "gadl",
    source: "https://commons.wikimedia.org/wiki/File:Runners_along_the_Seine_in_the_2007_Paris_Marathon.jpg",
    licence: { name: "CC BY-SA 2.0", url: "https://creativecommons.org/licenses/by-sa/2.0/" },
    changes: "Cropped.",
    thumb: "/img/home/pick-1.jpg",
    files: ["/img/home/pick-1.jpg", "/img/public/riverside.jpg"],
    pages: [HOME, { name: "About", href: "/about" }],
  },
  {
    title: "2021 London Marathon",
    author: "DanHuddleston",
    source: "https://commons.wikimedia.org/wiki/File:2021_London_Marathon.jpg",
    licence: { name: "CC BY-SA 4.0", url: "https://creativecommons.org/licenses/by-sa/4.0/" },
    changes: "Cropped.",
    thumb: "/img/home/pick-2.jpg",
    files: ["/img/home/pick-2.jpg"],
    pages: [HOME],
  },
  {
    title: "Chicago 2005 marathon start",
    author: "Richard Smith",
    source: "https://commons.wikimedia.org/wiki/File:Chicago_2005_marathon_start.jpg",
    licence: { name: "CC BY 2.0", url: "https://creativecommons.org/licenses/by/2.0/" },
    changes: "Cropped and tinted.",
    thumb: "/img/auth/start-line-800.jpg",
    files: ["/img/auth/start-line.jpg", "/img/auth/start-line-800.jpg"],
    pages: [{ name: "For organizers", href: "/organizers" }, { name: "Staff sign-in", href: "/login" }, { name: "Staff invitations", href: "/invitations" }],
  },
  {
    title: "David Bizet, Marathon de Paris 2014",
    author: "Marie-Lan Nguyen",
    source: "https://commons.wikimedia.org/wiki/File:David_Bizet_-_Marathon_de_Paris_2014.jpg",
    licence: { name: "CC BY 3.0", url: "https://creativecommons.org/licenses/by/3.0/" },
    changes: "Cropped.",
    thumb: "/img/home/bib-read.jpg",
    files: ["/img/home/bib-read.jpg"],
    pages: [{ name: "Photo discovery", href: "/photo-discovery" }],
  },
];
