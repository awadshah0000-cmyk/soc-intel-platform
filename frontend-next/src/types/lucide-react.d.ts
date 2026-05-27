declare module "lucide-react" {
  import type { FC, SVGProps, ReactNode } from "react";

  export interface LucideProps extends Partial<SVGProps<SVGSVGElement>> {
    size?: string | number;
    absoluteStrokeWidth?: boolean;
  }

  export type LucideIcon = FC<LucideProps>;

  export const Shield: LucideIcon;
  export const Bell: LucideIcon;
  export const Activity: LucideIcon;
  export const ChevronLeft: LucideIcon;
  export const ChevronRight: LucideIcon;
  export const ChevronDown: LucideIcon;
  export const Search: LucideIcon;
  export const ArrowUpDown: LucideIcon;
  export const AlertTriangle: LucideIcon;
  export const ExternalLink: LucideIcon;
  export const TrendingUp: LucideIcon;
  export const TrendingDown: LucideIcon;
  export const Minus: LucideIcon;
  export const Eye: LucideIcon;
  export const Siren: LucideIcon;
  export const ShieldAlert: LucideIcon;
  export const Radio: LucideIcon;
  export const CircleOff: LucideIcon;
  export const Zap: LucideIcon;
  export const Sparkles: LucideIcon;
  export const BrainCircuit: LucideIcon;
  export const Info: LucideIcon;
  export const Bot: LucideIcon;
  export const Lightbulb: LucideIcon;
  export const ArrowLeft: LucideIcon;
  export const Target: LucideIcon;
  export const Clock: LucideIcon;
  export const Hash: LucideIcon;
  export const Globe: LucideIcon;
  export const Monitor: LucideIcon;
  export const User: LucideIcon;
  export const Server: LucideIcon;
  export const EyeOff: LucideIcon;
  export const LogOut: LucideIcon;
  export const Plus: LucideIcon;
  export const AlertCircle: LucideIcon;
}
