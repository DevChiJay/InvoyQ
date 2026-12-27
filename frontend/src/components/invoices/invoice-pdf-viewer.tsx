"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Download,
  Loader2,
  CheckCircle2,
  ImageIcon,
  Printer,
} from "lucide-react";
import { toast } from "sonner";
import type { Invoice, Client } from "@/types/api";
import type { jsPDF as jsPDFDocument } from "jspdf";
import { toPng } from "html-to-image";

/** The PDF is a picture of the preview, so lay a clickable link over its pay box (on each page it touches). */
function addPayLink(pdf: jsPDFDocument, preview: HTMLElement | null, url?: string | null) {
  const box = preview?.querySelector("[data-pay-link]")?.getBoundingClientRect();
  if (!preview || !box || !url) return;
  const page = preview.getBoundingClientRect();
  const mm = 210 / page.width;
  const top = (box.top - page.top) * mm;
  for (let n = Math.floor(top / 297); n <= Math.floor((top + box.height * mm) / 297); n++) {
    if (n >= pdf.getNumberOfPages()) break;
    pdf.setPage(n + 1);
    pdf.link((box.left - page.left) * mm, top - n * 297, box.width * mm, box.height * mm, { url });
  }
}

interface InvoicePDFViewerProps {
  invoice: Invoice;
  client?: Client;
  previewRef: React.RefObject<HTMLDivElement | null>;
  /** Marks a draft as Sent before a file with its pay link leaves; null when that failed. */
  onShare: () => Promise<Invoice | null>;
}

export function InvoicePDFViewer({
  invoice,
  previewRef,
  onShare,
}: InvoicePDFViewerProps) {
  const [isGenerating, setIsGenerating] = useState(false);
  const [isSavingImage, setIsSavingImage] = useState(false);
  const [isPrinting, setIsPrinting] = useState(false);
  const [lastDownloaded, setLastDownloaded] = useState<string | null>(null);
  const [lastImageSaved, setLastImageSaved] = useState<string | null>(null);
  const [lastPrinted, setLastPrinted] = useState<string | null>(null);

  const handleSaveAsImage = async () => {
    if (!previewRef.current) {
      toast.error("Invoice preview not ready");
      return;
    }

    setIsSavingImage(true);
    const loadingToast = toast.loading("Capturing invoice image...");

    try {
      const shared = await onShare();
      if (!shared) {
        toast.dismiss(loadingToast);
        return;
      }
      // Ensure the DOM is fully painted
      await new Promise((resolve) => setTimeout(resolve, 100));

      // Use html-to-image to let the browser render CSS (avoids lab() parsing issues)
      const dataUrl = await toPng(previewRef.current, {
        pixelRatio: 2, // good quality for sharing
        cacheBust: true,
        backgroundColor: "#ffffff",
        skipFonts: false,
      });

      const link = document.createElement("a");
      const safeNumber = invoice.number ?? "unknown";
      const filename = `invoice-${safeNumber.replace(/[^a-zA-Z0-9-]/g, "_")}.png`;
      link.href = dataUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);

      const now = new Date().toLocaleTimeString();
      setLastImageSaved(now);
      toast.success(`Image saved as ${filename}`, { id: loadingToast });
    } catch (error) {
      console.error("Error saving image:", error);
      toast.error("Failed to save image. Please try again.", {
        id: loadingToast,
      });
    } finally {
      setIsSavingImage(false);
    }
  };

  const handleDownloadPDF = async () => {
    if (!previewRef.current) {
      toast.error("Invoice preview not ready");
      return;
    }

    setIsGenerating(true);
    const loadingToast = toast.loading("Generating PDF...");

    try {
      const shared = await onShare();
      if (!shared) {
        toast.dismiss(loadingToast);
        return;
      }
      // Wait to ensure the node is fully painted
      await new Promise((resolve) => setTimeout(resolve, 100));

      // Render to PNG using html-to-image (avoids html2canvas color parsing)
      const dataUrl = await toPng(previewRef.current, {
        pixelRatio: 3, // higher quality for PDF
        cacheBust: true,
        backgroundColor: "#ffffff",
        skipFonts: false,
      });

      // Load the image to get natural dimensions
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const i = new Image();
        i.onload = () => resolve(i);
        i.onerror = reject;
        i.src = dataUrl;
      });

      // PDF page size in mm (A4)
      const pdfWidth = 210;
      const pdfHeight = 297;

      // Scale the image to fit page width, keep aspect ratio
      const imgWidth = pdfWidth;
      const imgHeight = (img.height * imgWidth) / img.width;

      // Dynamically import jsPDF to avoid SSR issues
      const { default: jsPDF } = await import("jspdf");
      const pdf = new jsPDF({
        orientation: "portrait",
        unit: "mm",
        format: "a4",
        compress: true,
      });

      // Add first page
      pdf.addImage(
        dataUrl,
        "PNG",
        0,
        0,
        imgWidth,
        imgHeight,
        undefined,
        "FAST",
      );

      // Add overflow pages if the image is taller than one page
      let heightLeft = imgHeight - pdfHeight;
      let position = -pdfHeight; // start drawing next slice higher up
      while (heightLeft > 0) {
        pdf.addPage();
        pdf.addImage(
          dataUrl,
          "PNG",
          0,
          position,
          imgWidth,
          imgHeight,
          undefined,
          "FAST",
        );
        heightLeft -= pdfHeight;
        position -= pdfHeight;
      }
      addPayLink(pdf, previewRef.current, shared.pay_url);

      const safeNumber = invoice.number ?? "unknown";
      const filename = `invoice-${safeNumber.replace(/[^a-zA-Z0-9-]/g, "_")}.pdf`;
      pdf.save(filename);

      const now = new Date().toLocaleTimeString();
      setLastDownloaded(now);
      toast.success(`PDF downloaded successfully as ${filename}`, {
        id: loadingToast,
      });
    } catch (error) {
      console.error("Error generating PDF:", error);
      toast.error("Failed to generate PDF. Please try again.", {
        id: loadingToast,
      });
    } finally {
      setIsGenerating(false);
    }
  };

  const handlePrint = async () => {
    if (!previewRef.current) {
      toast.error("Invoice preview not ready");
      return;
    }

    setIsPrinting(true);
    const loadingToast = toast.loading("Preparing invoice for printing...");

    try {
      const shared = await onShare();
      if (!shared) {
        toast.dismiss(loadingToast);
        return;
      }
      // Wait to ensure the node is fully painted
      await new Promise((resolve) => setTimeout(resolve, 100));

      // Render to PNG using html-to-image
      const dataUrl = await toPng(previewRef.current, {
        pixelRatio: 3, // higher quality for print
        cacheBust: true,
        backgroundColor: "#ffffff",
        skipFonts: false,
      });

      // Load the image to get natural dimensions
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const i = new Image();
        i.onload = () => resolve(i);
        i.onerror = reject;
        i.src = dataUrl;
      });

      // PDF page size in mm (A4)
      const pdfWidth = 210;
      const pdfHeight = 297;

      // Scale the image to fit page width, keep aspect ratio
      const imgWidth = pdfWidth;
      const imgHeight = (img.height * imgWidth) / img.width;

      // Dynamically import jsPDF to avoid SSR issues
      const { default: jsPDF } = await import("jspdf");
      const pdf = new jsPDF({
        orientation: "portrait",
        unit: "mm",
        format: "a4",
        compress: true,
      });

      // Add first page
      pdf.addImage(
        dataUrl,
        "PNG",
        0,
        0,
        imgWidth,
        imgHeight,
        undefined,
        "FAST",
      );

      // Add overflow pages if the image is taller than one page
      let heightLeft = imgHeight - pdfHeight;
      let position = -pdfHeight;
      while (heightLeft > 0) {
        pdf.addPage();
        pdf.addImage(
          dataUrl,
          "PNG",
          0,
          position,
          imgWidth,
          imgHeight,
          undefined,
          "FAST",
        );
        heightLeft -= pdfHeight;
        position -= pdfHeight;
      }
      addPayLink(pdf, previewRef.current, shared.pay_url);

      // Create a blob URL and open in new window for printing
      const pdfBlob = pdf.output("blob");
      const blobUrl = URL.createObjectURL(pdfBlob);

      // Open in new window and trigger print
      const printWindow = window.open(blobUrl, "_blank");

      if (printWindow) {
        printWindow.addEventListener("load", () => {
          printWindow.print();
        });

        const now = new Date().toLocaleTimeString();
        setLastPrinted(now);
        toast.success("Print dialog opened", { id: loadingToast });
      } else {
        // If popup was blocked, fallback to download
        toast.warning(
          "Pop-up blocked. Please allow pop-ups or use Download PDF instead.",
          { id: loadingToast },
        );
      }
    } catch (error) {
      console.error("Error preparing print:", error);
      toast.error("Failed to prepare invoice for printing. Please try again.", {
        id: loadingToast,
      });
    } finally {
      setIsPrinting(false);
    }
  };

  return (
    <Card>
      <CardContent className="p-6">
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold">
                Download & Print Invoice
              </h2>
              <p className="text-sm text-muted-foreground">
                Save as PDF, image, or print directly
              </p>
            </div>

            <div className="flex flex-wrap gap-3">
              <Button
                onClick={handleSaveAsImage}
                disabled={isSavingImage || isGenerating || isPrinting}
                size="lg"
                variant="outline"
              >
                {isSavingImage ? (
                  <>
                    <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                    Saving...
                  </>
                ) : (
                  <>
                    <ImageIcon className="mr-2 h-5 w-5" />
                    Save Image
                  </>
                )}
              </Button>

              <Button
                onClick={handlePrint}
                disabled={isPrinting || isGenerating || isSavingImage}
                size="lg"
                variant="outline"
              >
                {isPrinting ? (
                  <>
                    <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                    Preparing...
                  </>
                ) : (
                  <>
                    <Printer className="mr-2 h-5 w-5" />
                    Print
                  </>
                )}
              </Button>

              <Button
                onClick={handleDownloadPDF}
                disabled={isGenerating || isSavingImage || isPrinting}
                size="lg"
              >
                {isGenerating ? (
                  <>
                    <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                    Generating...
                  </>
                ) : (
                  <>
                    <Download className="mr-2 h-5 w-5" />
                    Download PDF
                  </>
                )}
              </Button>
            </div>
          </div>

          {(lastDownloaded || lastImageSaved || lastPrinted) &&
            !isGenerating &&
            !isSavingImage &&
            !isPrinting && (
              <div className="space-y-2">
                {lastDownloaded && (
                  <div className="flex items-center gap-2 text-sm text-muted-foreground bg-muted p-3 rounded-md">
                    <CheckCircle2 className="h-4 w-4 text-success" />
                    <span>PDF downloaded at {lastDownloaded}</span>
                  </div>
                )}
                {lastImageSaved && (
                  <div className="flex items-center gap-2 text-sm text-muted-foreground bg-muted p-3 rounded-md">
                    <CheckCircle2 className="h-4 w-4 text-success" />
                    <span>Image saved at {lastImageSaved}</span>
                  </div>
                )}
                {lastPrinted && (
                  <div className="flex items-center gap-2 text-sm text-muted-foreground bg-muted p-3 rounded-md">
                    <CheckCircle2 className="h-4 w-4 text-success" />
                    <span>Print dialog opened at {lastPrinted}</span>
                  </div>
                )}
              </div>
            )}

        </div>
      </CardContent>
    </Card>
  );
}
