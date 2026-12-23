import React from "react";

interface VeilLogoProps {
  size?: number;
  className?: string;
}

export const VeilLogo: React.FC<VeilLogoProps> = ({ size = 22, className = "" }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 64 64"
    fill="none"
    className={className}
    aria-label="Veil Logo"
  >
    <rect x="2" y="2" width="60" height="60" rx="18" fill="#0B0B0D" />
    <rect x="19" y="20" width="9" height="24" rx="4.5" fill="#F8FAFC" />
    <rect x="36" y="20" width="9" height="24" rx="4.5" fill="#F8FAFC" />
  </svg>
);
