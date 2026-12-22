import React, { useState } from 'react';
import {
  View,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  ActivityIndicator,
  FlatList,
  Platform,
  Alert,
  Linking,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { Stack, router, useLocalSearchParams } from 'expo-router';
import { Icon } from "@/components/ui/Icon";
import * as Print from 'expo-print';
import * as Sharing from 'expo-sharing';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useTheme } from '@/hooks/useTheme';
import { useInvoice, useDeleteInvoice, useUpdateInvoice, useSendInvoiceEmail } from '@/hooks/useInvoices';
import { Button, Card, ErrorState } from '@/components/ui';
import { PayLinkCard } from '@/components/invoices/PayLinkCard';
import { useAppActive } from '@/hooks/useAppActive';
import { whatsAppShareUrl } from '@/utils/share';
import { confirmDelete, showError, confirmAction } from '@/utils/alerts';
import { formatCurrency, formatDate, invoiceStatusLabel } from '@/utils/formatters';
import { generateInvoiceHTML } from '@/utils/invoicePrint';
import { MIN_TOUCH_TARGET } from '@/constants/colors';

const getStatusColor = (status: string, colors: any) => {
  switch (status) {
    case 'draft':
      return colors.textSecondary;
    case 'sent':
      return colors.info;
    case 'paid':
      return colors.success;
    case 'overdue':
      return colors.error;
    case 'cancelled':
      return colors.textTertiary;
    default:
      return colors.textSecondary;
  }
};

const getStatusBgColor = (status: string, colors: any) => {
  switch (status) {
    case 'draft':
      return colors.textSecondary + '20';
    case 'sent':
      return colors.info + '20';
    case 'paid':
      return colors.success + '20';
    case 'overdue':
      return colors.error + '20';
    case 'cancelled':
      return colors.textTertiary + '20';
    default:
      return colors.textSecondary + '20';
  }
};

export default function InvoiceDetailScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { id, from } = useLocalSearchParams<{ id: string; from?: string }>();
  const { data: invoice, isLoading, refetch } = useInvoice(id);
  const deleteInvoice = useDeleteInvoice();
  const updateInvoice = useUpdateInvoice();
  const sendInvoiceEmail = useSendInvoiceEmail();
  const [isPrinting, setIsPrinting] = useState(false);
  // The client may have paid while the app was in the background
  useAppActive(() => void refetch());

  const handleBack = () => {
    if (from === 'dashboard') {
      router.push('/(tabs)');
    } else {
      router.back();
    }
  };

  const handleDelete = () => {
    if (!invoice) return;
    confirmDelete(`Invoice ${invoice.number || 'draft'}`, async () => {
      try {
        await deleteInvoice.mutateAsync(id);
        handleBack();
      } catch (error: any) {
        showError(error.response?.data?.detail || 'Failed to delete invoice');
      }
    });
  };

  const handleEdit = () => {
    if (invoice?.status !== 'draft') {
      confirmAction(
        'Edit Non-Draft Invoice',
        'This invoice is not a draft. Are you sure you want to edit it?',
        'Edit',
        () => router.push(`/invoices/edit/${id}`)
      );
    } else {
      router.push(`/invoices/edit/${id}`);
    }
  };

  const handleMarkAsPaid = () => {
    confirmAction('Mark as Paid', 'Mark this invoice as paid?', 'Confirm', async () => {
      try {
        await updateInvoice.mutateAsync({ id, data: { status: 'paid' } });
      } catch (error: any) {
        showError(error.response?.data?.detail || 'Failed to update invoice');
      }
    });
  };

  const handleSend = () => {
    const email = invoice?.client?.email;
    if (!email) {
      Alert.alert(
        'No Email Address',
        'This client does not have an email address. Please add one before sending.',
        [{ text: 'OK' }]
      );
      return;
    }

    confirmAction(
      'Send Invoice',
      `Send this invoice to ${email}?`,
      'Send',
      async () => {
        try {
          await sendInvoiceEmail.mutateAsync({ id });
          Alert.alert(
            'Success',
            `Invoice sent successfully to ${email}`,
            [{ text: 'OK' }]
          );
        } catch (error: any) {
          showError(error.response?.data?.detail || 'Failed to send invoice');
        }
      }
    );
  };


  const handleWhatsApp = () => {
    if (!invoice) return;
    Linking.openURL(whatsAppShareUrl(invoice)).catch(() => showError("Couldn't open WhatsApp"));
  };

  const handlePrint = async () => {
    if (!invoice) return;
    
    setIsPrinting(true);
    try {
      // Generate HTML for the invoice
      const html = generateInvoiceHTML(invoice);
      
      // Create PDF
      const { uri } = await Print.printToFileAsync({ 
        html,
        base64: false 
      });
      
      // Check if sharing is available
      const isAvailable = await Sharing.isAvailableAsync();
      
      if (isAvailable) {
        // Share the PDF
        await Sharing.shareAsync(uri, {
          mimeType: 'application/pdf',
          dialogTitle: `Invoice ${invoice.number || 'Draft'}`,
          UTI: 'com.adobe.pdf',
        });
      } else {
        // Fallback to print dialog on platforms that don't support sharing
        await Print.printAsync({ 
          html 
        });
      }

    } catch (error: any) {
      console.error('Print error:', error);
      Alert.alert(
        'Print Error',
        'Failed to generate or print invoice. Please try again.',
        [{ text: 'OK' }]
      );
    } finally {
      setIsPrinting(false);
    }
  };


  if (isLoading) {
    return (
      <View style={[styles.container, styles.centered, { backgroundColor: colors.background }]}>
        <ActivityIndicator size="large" color={colors.primaryText} />
      </View>
    );
  }

  if (!invoice) {
    return (
      <View style={[styles.container, styles.centered, { backgroundColor: colors.background }]}>
        <ErrorState
          title="Invoice not found"
          message="It may have been deleted, or it couldn't be loaded. Check your connection and try again."
          onRetry={() => refetch()}
        />
      </View>
    );
  }

  const statusColor = getStatusColor(invoice.status, colors);
  const statusBgColor = getStatusBgColor(invoice.status, colors);

  return (
    <View style={[styles.container, { backgroundColor: colors.background }]}>
      <Stack.Screen
        options={{
          title: invoice.number || 'Draft Invoice',
          headerStyle: { backgroundColor: colors.surface },
          headerTintColor: colors.text,
          gestureEnabled: from !== 'dashboard',
          headerLeft: () => (
            <TouchableOpacity onPress={handleBack} accessibilityRole="button"
                accessibilityLabel="Go back"
                style={styles.headerButton}>
              <Icon name="arrow-back" size={24} color={colors.text} />
            </TouchableOpacity>
          ),
          headerRight: () => (
            <View style={styles.headerActions}>
              <TouchableOpacity 
                onPress={handlePrint} 
                accessibilityRole="button"
                accessibilityLabel="Print invoice"
                style={styles.headerButton}
                disabled={isPrinting}
              >
                <Icon 
                  name={isPrinting ? "hourglass-outline" : "print-outline"} 
                  size={22} 
                  color={isPrinting ? colors.textSecondary : colors.primaryText} 
                />
              </TouchableOpacity>
              <TouchableOpacity onPress={handleEdit} accessibilityRole="button"
                accessibilityLabel="Edit invoice"
                style={styles.headerButton}>
                <Icon name="pencil" size={22} color={colors.primaryText} />
              </TouchableOpacity>
              <TouchableOpacity onPress={handleDelete} accessibilityRole="button"
                accessibilityLabel="Delete invoice"
                style={styles.headerButton}>
                <Icon name="trash-outline" size={22} color={colors.errorText} />
              </TouchableOpacity>
            </View>
          ),
        }}
      />

      <ScrollView style={styles.content} contentContainerStyle={{ paddingBottom: Math.max(insets.bottom + 80, 96) }} showsVerticalScrollIndicator={false}>
        {/* Status Badge */}
        <View style={[styles.statusBadge, { backgroundColor: statusBgColor }]}>
          <Text style={[styles.statusText, { color: statusColor }]}>{invoiceStatusLabel(invoice)}</Text>
        </View>

        {/* Total Amount Card */}
        <Card style={styles.totalCard}>
          <Text style={[styles.totalLabel, { color: colors.textSecondary }]}>Total Amount</Text>
          <Text style={[styles.totalAmount, { color: colors.primaryText }]}>
            {formatCurrency(parseFloat(invoice.total || '0'), invoice.currency)}
          </Text>
        </Card>

        <PayLinkCard invoice={invoice} />

        {invoice.status !== 'cancelled' && (
          <Button
            title="Share on WhatsApp"
            onPress={handleWhatsApp}
            variant="outline"
            style={styles.card}
            icon={<Icon name="share-outline" size={20} color={colors.accentFg} />}
          />
        )}

        {/* Client Info Card */}
        {invoice.client && (
          <Card style={styles.card}>
            <Text style={[styles.cardTitle, { color: colors.text }]}>Client</Text>
            <View style={styles.detailRow}>
              <Icon name="person-outline" size={20} color={colors.primaryText} />
              <Text style={[styles.detailText, { color: colors.text }]}>{invoice.client.name}</Text>
            </View>
            {invoice.client.email && (
              <View style={styles.detailRow}>
                <Icon name="mail-outline" size={20} color={colors.primaryText} />
                <Text style={[styles.detailText, { color: colors.text }]}>{invoice.client.email}</Text>
              </View>
            )}
            {invoice.client.phone && (
              <View style={styles.detailRow}>
                <Icon name="call-outline" size={20} color={colors.primaryText} />
                <Text style={[styles.detailText, { color: colors.text }]}>{invoice.client.phone}</Text>
              </View>
            )}
            {invoice.client.address && (
              <View style={styles.detailRow}>
                <Icon name="location-outline" size={20} color={colors.primaryText} />
                <Text style={[styles.detailText, { color: colors.text }]}>{invoice.client.address}</Text>
              </View>
            )}
          </Card>
        )}

        {/* Invoice Details Card */}
        <Card style={styles.card}>
          <Text style={[styles.cardTitle, { color: colors.text }]}>Invoice Details</Text>

          {invoice.number && (
            <View style={styles.infoRow}>
              <Text style={[styles.infoLabel, { color: colors.textSecondary }]}>Invoice Number</Text>
              <Text style={[styles.infoValue, { color: colors.text }]}>{invoice.number}</Text>
            </View>
          )}

          <View style={styles.infoRow}>
            <Text style={[styles.infoLabel, { color: colors.textSecondary }]}>Issue Date</Text>
            <Text style={[styles.infoValue, { color: colors.text }]}>
              {invoice.issued_date ? formatDate(invoice.issued_date) : 'N/A'}
            </Text>
          </View>

          <View style={styles.infoRow}>
            <Text style={[styles.infoLabel, { color: colors.textSecondary }]}>Due Date</Text>
            <Text style={[styles.infoValue, { color: colors.text }]}>
              {invoice.due_date ? formatDate(invoice.due_date) : 'N/A'}
            </Text>
          </View>

          <View style={styles.infoRow}>
            <Text style={[styles.infoLabel, { color: colors.textSecondary }]}>Currency</Text>
            <Text style={[styles.infoValue, { color: colors.text }]}>{invoice.currency}</Text>
          </View>
        </Card>

        {/* Line Items Card */}
        <Card style={styles.card}>
          <Text style={[styles.cardTitle, { color: colors.text }]}>Items</Text>

          {invoice.items.map((item, index) => (
            <View key={index} style={[styles.lineItem, index < invoice.items.length - 1 && { borderBottomWidth: 1, borderBottomColor: colors.border }]}>
              <View style={styles.lineItemHeader}>
                <Text style={[styles.itemDescription, { color: colors.text }]}>{item.description}</Text>
                <Text style={[styles.itemAmount, { color: colors.text }]}>
                  {formatCurrency(parseFloat(item.amount), invoice.currency)}
                </Text>
              </View>
              <View style={styles.lineItemDetails}>
                <Text style={[styles.itemDetail, { color: colors.textSecondary }]}>
                  {item.quantity} × {formatCurrency(parseFloat(item.unit_price), invoice.currency)}
                </Text>
                {parseFloat(item.tax_rate) > 0 && (
                  <Text style={[styles.itemDetail, { color: colors.textSecondary }]}>
                    Tax: {item.tax_rate}%
                  </Text>
                )}
              </View>
            </View>
          ))}
        </Card>

        {/* Totals Card */}
        <Card style={styles.card}>
          <View style={styles.totalRow}>
            <Text style={[styles.totalRowLabel, { color: colors.textSecondary }]}>Subtotal</Text>
            <Text style={[styles.totalRowValue, { color: colors.text }]}>
              {formatCurrency(parseFloat(invoice.subtotal || '0'), invoice.currency)}
            </Text>
          </View>

          {parseFloat(invoice.discount || '0') > 0 && (
            <View style={styles.totalRow}>
              <Text style={[styles.totalRowLabel, { color: colors.textSecondary }]}>Discount ({invoice.discount}%)</Text>
              <Text style={[styles.totalRowValue, { color: colors.errorText }]}>
                -{formatCurrency((parseFloat(invoice.subtotal || '0') * parseFloat(invoice.discount || '0')) / 100, invoice.currency)}
              </Text>
            </View>
          )}

          {parseFloat(invoice.tax || '0') > 0 && (
            <View style={styles.totalRow}>
              <Text style={[styles.totalRowLabel, { color: colors.textSecondary }]}>Tax ({invoice.tax}%)</Text>
              <Text style={[styles.totalRowValue, { color: colors.text }]}>
                {formatCurrency(
                  ((parseFloat(invoice.subtotal || '0') - (parseFloat(invoice.subtotal || '0') * parseFloat(invoice.discount || '0')) / 100) * parseFloat(invoice.tax || '0')) / 100,
                  invoice.currency
                )}
              </Text>
            </View>
          )}

          <View style={[styles.totalRow, styles.grandTotal, { borderTopColor: colors.border }]}>
            <Text style={[styles.grandTotalLabel, { color: colors.text }]}>Total</Text>
            <Text style={[styles.grandTotalValue, { color: colors.primaryText }]}>
              {formatCurrency(parseFloat(invoice.total || '0'), invoice.currency)}
            </Text>
          </View>
        </Card>

        {/* Notes Card */}
        {invoice.notes && (
          <Card style={styles.card}>
            <Text style={[styles.cardTitle, { color: colors.text }]}>Notes</Text>
            <Text style={[styles.notesText, { color: colors.textSecondary }]}>{invoice.notes}</Text>
          </Card>
        )}
      </ScrollView>

      {/* Action Buttons */}
      {invoice.status !== 'paid' && invoice.status !== 'cancelled' && (
        <View style={[styles.footer, { borderTopColor: colors.border, paddingBottom: Math.max(insets.bottom, 16) }]}>
          {invoice.status === 'draft' && (
            <TouchableOpacity
              style={[styles.actionButton, { backgroundColor: colors.primary }]}
              onPress={handleSend}
            >
              <Icon name="send" size={20} color="#FFFFFF" />
              <Text style={styles.actionButtonText}>Send</Text>
            </TouchableOpacity>
          )}
          {(invoice.status === 'sent' || invoice.status === 'overdue') && (
            <TouchableOpacity
              style={[styles.actionButton, { backgroundColor: colors.success }]}
              onPress={handleMarkAsPaid}
            >
              <Icon name="checkmark-circle" size={20} color="#FFFFFF" />
              <Text style={styles.actionButtonText}>Mark as Paid</Text>
            </TouchableOpacity>
          )}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  centered: {
    justifyContent: 'center',
    alignItems: 'center',
  },
  headerActions: {
    flexDirection: 'row',
  },
  headerButton: {
    minWidth: MIN_TOUCH_TARGET,
    minHeight: MIN_TOUCH_TARGET,
    alignItems: 'center',
    justifyContent: 'center',
  },
  content: {
    flex: 1,
    padding: 16,
  },
  statusBadge: {
    alignSelf: 'flex-start',
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
    marginBottom: 16,
  },
  statusText: {
    fontSize: 12,
    fontWeight: '700',
  },
  totalCard: {
    alignItems: 'center',
    paddingVertical: 24,
    marginBottom: 16,
  },
  totalLabel: {
    fontSize: 14,
    marginBottom: 8,
  },
  totalAmount: {
    fontSize: 36,
    fontWeight: '700',
  },
  card: {
    marginBottom: 16,
  },
  cardTitle: {
    fontSize: 16,
    fontWeight: '600',
    marginBottom: 16,
  },
  detailRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginBottom: 12,
  },
  detailText: {
    fontSize: 16,
  },
  infoRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  infoLabel: {
    fontSize: 14,
  },
  infoValue: {
    fontSize: 14,
    fontWeight: '500',
  },
  lineItem: {
    paddingVertical: 12,
  },
  lineItemHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 4,
  },
  itemDescription: {
    fontSize: 16,
    fontWeight: '500',
    flex: 1,
  },
  itemAmount: {
    fontSize: 16,
    fontWeight: '600',
  },
  lineItemDetails: {
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  itemDetail: {
    fontSize: 14,
  },
  totalRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  totalRowLabel: {
    fontSize: 14,
  },
  totalRowValue: {
    fontSize: 14,
    fontWeight: '500',
  },
  grandTotal: {
    borderTopWidth: 1,
    marginTop: 8,
    paddingTop: 12,
  },
  grandTotalLabel: {
    fontSize: 16,
    fontWeight: '700',
  },
  grandTotalValue: {
    fontSize: 18,
    fontWeight: '700',
  },
  notesText: {
    fontSize: 16,
    lineHeight: 24,
  },
  footer: {
    paddingHorizontal: 16,
    paddingTop: 16,
    borderTopWidth: 1,
  },
  actionButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 14,
    borderRadius: 8,
    gap: 8,
  },
  actionButtonText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '600',
  },
  errorText: {
    fontSize: 16,
  },
});
