"use client";

import dynamic from "next/dynamic";
import Script from "next/script";
import { usePathname } from "next/navigation";

// Only import analytics in production
const GoogleAnalytics = dynamic(() =>
  process.env.NODE_ENV === "production"
    ? import("@/components/landing/google-analytics").then((mod) => mod.GoogleAnalytics)
    : Promise.resolve(() => null),
);

/**
 * Analytics and live chat for every page except the public pay page: its address is the only key
 * to a customer's invoice, so it must not be sent to third parties.
 */
export function SiteScripts() {
  const pathname = usePathname();
  const umamiUrl = process.env.NEXT_PUBLIC_UMAMI_SCRIPT_URL;
  const umamiId = process.env.NEXT_PUBLIC_UMAMI_WEBSITE_ID;

  if (pathname?.startsWith("/pay/")) return null;

  return (
    <>
      {umamiUrl && umamiId && (
        <Script async src={umamiUrl} data-website-id={umamiId} strategy="afterInteractive" />
      )}
      {process.env.NODE_ENV === "production" && <GoogleAnalytics />}
      {/* Smartsupp Live Chat */}
      <Script
        id="smartsupp-chat"
        // The chat widget isn't needed to read or use the page: load it once the browser is idle.
        strategy="lazyOnload"
        dangerouslySetInnerHTML={{
          __html: `
              var _smartsupp = _smartsupp || {};
              _smartsupp.key = '0b3647964b5b16625001024b1b4fc770795c3908';
              window.smartsupp||(function(d) {
                var s,c,o=smartsupp=function(){ o._.push(arguments)};o._=[];
                s=d.getElementsByTagName('script')[0];c=d.createElement('script');
                c.type='text/javascript';c.charset='utf-8';c.async=true;
                c.src='https://www.smartsuppchat.com/loader.js?';s.parentNode.insertBefore(c,s);
              })(document);
            `,
        }}
      />
    </>
  );
}
