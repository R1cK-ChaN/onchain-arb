import sharp from 'sharp';
import plate from '../assets/social-card.svg?raw';

export async function GET() {
  const png = await sharp(Buffer.from(plate)).png().toBuffer();
  return new Response(new Uint8Array(png), { headers: { 'Content-Type': 'image/png' } });
}
