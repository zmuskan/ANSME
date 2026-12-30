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

export const PAGE = { width: 1240, height: 1500 };
const MARGIN = 124;
const INK = "#181818";
const MARKS: Record<CellStatus, string> = {
  met: "#1b6b43",
  not_met: "#a8382f",
  unknown: "#5f5f5b",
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
    c.fillStyle = "#ffffff";
    c.fillRect(0, 0, PAGE.width, PAGE.height);
    c.fillStyle = INK;
    c.textBaseline = "alphabetic";

    const at = new Map<string, Spot>();
    const remember = (text: string, x: number, y: number, size: number) =>
      at.set(text, { x, y: y - size * 0.8, width: c.measureText(text).width, height: size * 1.12 });

    c.font = `600 34px ${sans}`;
    c.fillText(listing.brand, MARGIN, 120);
    c.fillRect(MARGIN, 150, right - MARGIN, 4);
    c.font = `640 104px ${serif}`;
    c.fillText(listing.title, MARGIN, 290);
    // Besley has no rupee sign, so prices are set in Libre Franklin.
    c.font = `640 60px ${sans}`;
    c.fillText(listing.price, MARGIN, 392);
    const priceWidth = c.measureText(listing.price).width;
    c.font = `520 38px ${sans}`;
    c.fillText(listing.rating, MARGIN + priceWidth + 36, 390);

    let y = 530;
    c.font = `520 49px ${serif}`;
    for (const sentence of listing.description.split(/(?<=\.)\s+/)) {
      c.fillText(sentence, MARGIN, y);
      remember(sentence, MARGIN, y, 49);
      y += 80;
    }

    y += 56;
    c.font = `650 40px ${sans}`;
    c.fillText("Specifications", MARGIN, y);
    y += 30;
    for (const [name, value] of listing.specs) {
      c.fillStyle = "#d8d5ce";
      c.fillRect(MARGIN, y, right - MARGIN, 3);
      c.fillStyle = INK;
      y += 70;
      c.font = `540 46px ${sans}`;
      c.fillText(name, MARGIN, y);
      const x = MARGIN + 440;
      c.font = `680 46px ${sans}`;
      c.fillText(value, x, y);
      const spot = {
        x: MARGIN,
        y: y - 42,
        width: x - MARGIN + c.measureText(value).width,
        height: 56,
      };
      at.set(`${name}: ${value}`, spot);
      y += 28;
    }

    // Nothing on the page answers the rest, so their mark sits in the empty part.
    y += 92;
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
        c.fillStyle = "#f2e46c";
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
        c.font = '680 66px "Besley Variable", Georgia, serif';
        c.textAlign = "center";
        c.fillText("?", mx, my + 20);
        c.textAlign = "left";
      }
      if (text === null) {
        c.font = 'italic 460 46px "Besley Variable", Georgia, serif';
        c.fillText(`“${need}” isn't answered anywhere here`, x, my + 14);
      }
      c.restore();
    });
  }
}
