export interface Show {
  id: { slug: string; [key: string]: string | number };
  title: string;
  overview?: string;
  network?: string;
  status?: string;
  config?: Record<string, unknown>;
  [key: string]: unknown;
}
