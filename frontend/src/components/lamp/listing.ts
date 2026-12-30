import type { CellStatus } from "@/lib/decision-view";

export interface ListingFinding {
  need: string;
  status: CellStatus;
  /** The listing text that settled it, word for word. Null when nothing did. */
  text: string | null;
}

export interface Listing {
  title: string;
  brand: string;
  price: string;
  rating: string;
  description: string;
  specs: [string, string][];
  findings: ListingFinding[];
}

export const PAGE = { width: 1240, height: 1600 };
const MARGIN = 118;
const INK = "#241a26";
const MARKS: Record<CellStatus, string> = {
  met: "#0f6b45",
  not_met: "#b01e3a",
  unknown: "#5f5563",
};

/** A line of the page that can be lit, in page pixels. */
export interface Spot {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Draws the listing as a printed page, with ANSME's marks on top of it. */
export class ListingPage {
  readonly canvas = document.createElement("canvas");
  readonly spots: Spot[] = [];
  private readonly print = document.createElement("canvas");

  constructor(private readonly listing: Listing) {
    for (const canvas of [this.canvas, this.print]) {
      canvas.width = PAGE.width;
      canvas.height = PAGE.height;
    }
    this.drawPrint();
    this.draw(listing.findings.map(() => 0));
  }

  private drawPrint(): void {
    const { listing } = this;
    const c = this.print.getContext("2d")!;
    const serif = '"Besley Variable", Georgia, serif';
    const sans = '"Libre Franklin Variable", Arial, sans-serif';
    const right = PAGE.width - MARGIN;
    c.fillStyle = "#fbfafb";
    c.fillRect(0, 0, PAGE.width, PAGE.height);
    c.fillStyle = INK;
    c.textBaseline = "alphabetic";

    const at = new Map<string, Spot>();
    const remember = (text: string, x: number, y: number, size: number) =>
      at.set(text, { x, y: y - size * 0.8, width: c.measureText(text).width, height: size * 1.12 });

    c.font = `600 30px ${sans}`;
    c.fillText(listing.brand, MARGIN, 128);
    c.fillRect(MARGIN, 158, right - MARGIN, 3);
    c.font = `640 88px ${serif}`;
    c.fillText(listing.title, MARGIN, 280);
    c.font = `560 50px ${serif}`;
    c.fillText(listing.price, MARGIN, 366);
    const priceWidth = c.measureText(listing.price).width;
    c.font = `520 32px ${sans}`;
    c.fillText(listing.rating, MARGIN + priceWidth + 34, 363);

    let y = 500;
    c.font = `520 45px ${serif}`;
    for (const sentence of listing.description.split(/(?<=\.)\s+/)) {
      c.fillText(sentence, MARGIN, y);
      remember(sentence, MARGIN, y, 45);
      y += 74;
    }

    y += 62;
    c.font = `650 34px ${sans}`;
    c.fillText("Specifications", MARGIN, y);
    y += 30;
    for (const [name, value] of listing.specs) {
      c.fillStyle = "rgb(36 26 38 / 0.3)";
      c.fillRect(MARGIN, y, right - MARGIN, 2);
      c.fillStyle = INK;
      y += 62;
      c.font = `540 38px ${sans}`;
      c.fillText(name, MARGIN, y);
      const x = MARGIN + 430;
      c.font = `680 38px ${sans}`;
      c.fillText(value, x, y);
      const spot = {
        x: MARGIN,
        y: y - 34,
        width: x - MARGIN + c.measureText(value).width,
        height: 46,
      };
      at.set(`${name}: ${value}`, spot);
      y += 26;
    }

    // Nothing on the page answers the rest, so their mark sits in the empty part.
    y += 120;
    for (const { text } of listing.findings) {
      const spot = text === null ? undefined : at.get(text);
      this.spots.push(spot ?? { x: MARGIN, y, width: 0, height: 60 });
      if (!spot) y += 100;
    }
  }

  /** `shown` holds how far each finding is revealed, from 0 to 1. */
  draw(shown: readonly number[]): void {
    const c = this.canvas.getContext("2d")!;
    c.drawImage(this.print, 0, 0);
    this.listing.findings.forEach(({ status, text, need }, index) => {
      const amount = shown[index] ?? 0;
      if (amount <= 0.01) return;
      const { x, y, width, height } = this.spots[index]!;
      const drawn = Math.min(1, amount * 1.4);

      if (width) {
        c.save();
        c.globalCompositeOperation = "multiply";
        c.fillStyle = "#ffe14d";
        c.beginPath();
        c.moveTo(x - 14, y + 3);
        c.lineTo(x - 14 + (width + 30) * drawn, y - 3);
        c.lineTo(x - 14 + (width + 26) * drawn, y + height + 1);
        c.lineTo(x - 18, y + height + 6);
        c.fill();
        c.restore();
      }

      c.save();
      c.globalAlpha = Math.min(1, amount * 2);
      c.strokeStyle = c.fillStyle = MARKS[status];
      c.lineWidth = 9;
      c.lineCap = c.lineJoin = "round";
      const mx = MARGIN - 74;
      const my = y + height / 2;
      const stroke = (points: [number, number][]) => {
        c.beginPath();
        points.forEach(([px, py], i) => c[i ? "lineTo" : "moveTo"](mx + px, my + py));
        c.stroke();
      };
      if (status === "met")
        stroke([
          [-16, 2],
          [-4, 16],
          [20, -18],
        ]);
      else if (status === "not_met") {
        stroke([
          [-15, -16],
          [16, 16],
        ]);
        stroke([
          [15, -17],
          [-14, 16],
        ]);
      } else {
        c.font = '680 58px "Besley Variable", Georgia, serif';
        c.textAlign = "center";
        c.fillText("?", mx, my + 20);
        c.textAlign = "left";
      }
      if (text === null) {
        c.font = 'italic 460 40px "Besley Variable", Georgia, serif';
        c.fillText(`“${need}” isn't answered anywhere here`, x, my + 14);
      }
      c.restore();
    });
  }
}
