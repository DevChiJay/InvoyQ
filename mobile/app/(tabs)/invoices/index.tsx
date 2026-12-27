import {
  View,
  FlatList,
  StyleSheet,
  TouchableOpacity,
  ActivityIndicator,
  RefreshControl,
} from "react-native";
import { Text } from "@/components/ui/Text";
import { Stack, router } from "expo-router";
import { useInfiniteInvoices } from "@/hooks/useInvoices";
import { useTheme } from "@/hooks/useTheme";
import { Card } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import {
  SearchBar,
  FilterChip,
  EmptyState,
  ErrorState,
  FAB,
} from "@/components/ui";
import { useTabBarInset } from "@/hooks/useTabBarInset";
import { useDebounce } from "@/hooks/useDebounce";
import { useFilterState } from "@/hooks/useFilterState";
import { radius, space, type } from "@/constants/theme";
import { Icon } from "@/components/ui/Icon";
import { formatCurrency, formatDate, invoiceStatusLabel } from "@/utils/formatters";
import { useState, useCallback, useEffect } from "react";

/** Loading placeholder in the invoice card's shape (v1.4), so nothing jumps when data arrives. */
function InvoiceCardSkeleton() {
  const { colors } = useTheme();
  const bar = (width: number, height: number, round = false) => (
    <View
      style={{
        width,
        height,
        borderRadius: round ? radius.full : radius.sm,
        backgroundColor: colors.surfaceSunken,
      }}
    />
  );
  return (
    <Card variant="elevated" style={styles.invoiceCard}>
      <View style={styles.invoiceHeader}>
        <View style={styles.invoiceInfo}>
          {bar(180, 20)}
          {bar(120, 16)}
        </View>
        {bar(56, 24, true)}
      </View>
      <View style={styles.invoiceDetails}>
        {bar(160, 14)}
        {bar(150, 14)}
      </View>
      <View style={[styles.totalContainer, { borderTopColor: colors.line }]}>
        {bar(48, 16)}
        {bar(112, 24)}
      </View>
    </Card>
  );
}

function InvoiceListSkeleton() {
  return (
    <View
      style={styles.listContent}
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel="Loading invoices"
    >
      {[0, 1, 2, 3].map((i) => (
        <InvoiceCardSkeleton key={i} />
      ))}
    </View>
  );
}

const statusFilters = [
  { label: "All", value: "all" },
  { label: "Draft", value: "draft" },
  { label: "Sent", value: "sent" },
  { label: "Paid", value: "paid" },
  { label: "Overdue", value: "overdue" },
  { label: "Cancelled", value: "cancelled" },
];

export default function InvoicesScreen() {
  const { colors } = useTheme();
  const { contentBottom } = useTabBarInset();
  const { filterState, isLoaded, updateFilter } = useFilterState("invoices");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedStatus, setSelectedStatus] = useState("all");
  const [refreshing, setRefreshing] = useState(false);
  const debouncedSearch = useDebounce(searchQuery, 300);

  const {
    data,
    isLoading,
    error,
    refetch,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfiniteInvoices({
    search: debouncedSearch || undefined,
    status: selectedStatus !== "all" ? selectedStatus : undefined,
    sort_by: "created_at",
    sort_order: -1,
  });

  const invoices = data?.pages.flatMap((p) => p.items) ?? [];

  // Restore filter state
  useEffect(() => {
    if (isLoaded) {
      if (filterState.searchQuery) {
        setSearchQuery(filterState.searchQuery);
      }
      if (filterState.selectedStatus && filterState.selectedStatus !== "all") {
        setSelectedStatus(filterState.selectedStatus);
      } else if (filterState.selectedStatus === "all") {
        updateFilter("selectedStatus", undefined);
      }
    }
  }, [isLoaded]);

  // Save filter state
  useEffect(() => {
    if (isLoaded && debouncedSearch !== undefined) {
      updateFilter("searchQuery", debouncedSearch);
    }
  }, [debouncedSearch, isLoaded]);

  useEffect(() => {
    if (isLoaded) {
      if (selectedStatus !== "all") {
        updateFilter("selectedStatus", selectedStatus);
      } else {
        updateFilter("selectedStatus", undefined);
      }
    }
  }, [selectedStatus, isLoaded]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await refetch();
    setRefreshing(false);
  };

  const onEndReached = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage) {
      fetchNextPage();
    }
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  const handleInvoicePress = (id: string) => {
    router.push({
      pathname: "/invoices/[id]",
      params: { id, from: "list" },
    });
  };

  const getStatusVariant = (status: string) => {
    switch (status) {
      case "paid":
        return "success";
      case "sent":
        return "info";
      case "overdue":
        return "error";
      case "cancelled":
        return "default";
      default:
        return "warning";
    }
  };

  return (
    <View style={[styles.container, { backgroundColor: colors.canvas }]}>
      <Stack.Screen
        options={{
          title: "Invoices",
          headerStyle: { backgroundColor: colors.surface },
          headerTintColor: colors.text,
        }}
      />

      {/* Search Bar */}
      <View style={styles.searchContainer}>
        <SearchBar
          value={searchQuery}
          onChangeText={setSearchQuery}
          placeholder="Search by client or invoice number"
        />
      </View>

      {/* Status Filters */}
      <View style={styles.filtersContainer}>
        <FlatList
          horizontal
          showsHorizontalScrollIndicator={false}
          data={statusFilters}
          keyExtractor={(item) => item.value}
          renderItem={({ item }) => (
            <FilterChip
              label={item.label}
              selected={selectedStatus === item.value}
              onPress={() => setSelectedStatus(item.value)}
            />
          )}
          contentContainerStyle={styles.filtersList}
        />
      </View>

      {/* Invoice List */}
      {isLoading ? (
        <InvoiceListSkeleton />
      ) : error ? (
        <ErrorState
          title="Failed to load invoices"
          message="We couldn't fetch your invoices. Please check your connection and try again."
          onRetry={refetch}
        />
      ) : (
      <FlatList
        data={invoices}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        keyExtractor={(item) => item.id}
        contentContainerStyle={[styles.listContent, { paddingBottom: contentBottom }]}
        onEndReached={onEndReached}
        onEndReachedThreshold={0.3}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={handleRefresh}
            colors={[colors.primary]}
          />
        }
        ListFooterComponent={
          isFetchingNextPage ? (
            <ActivityIndicator
              color={colors.primaryText}
              style={styles.loadingFooter}
            />
          ) : null
        }
        ListEmptyComponent={
          <EmptyState
            icon="document-text-outline"
            title={
              searchQuery || selectedStatus !== "all"
                ? "No invoices found"
                : "No invoices yet"
            }
            description={
              searchQuery || selectedStatus !== "all"
                ? "Try adjusting your filters"
                : "Tap the + button to create your first invoice. You can paste a WhatsApp order with Extract with AI."
            }
            actionLabel={
              !searchQuery && selectedStatus === "all"
                ? "Create Invoice"
                : undefined
            }
            onAction={
              !searchQuery && selectedStatus === "all"
                ? () => router.push("/invoices/create")
                : undefined
            }
          />
        }
        renderItem={({ item }) => (
          <TouchableOpacity
            onPress={() => handleInvoicePress(item.id)}
            accessibilityRole="button"
            accessibilityLabel={`Invoice ${item.number || item.id.slice(-6)}, ${invoiceStatusLabel(item).toLowerCase()}`}
          >
            <Card variant="elevated" style={styles.invoiceCard}>
              <View style={styles.invoiceHeader}>
                <View style={styles.invoiceInfo}>
                  <Text
                    style={[styles.invoiceNumber, { color: colors.fg }]}
                    numberOfLines={1}
                    adjustsFontSizeToFit
                    minimumFontScale={0.75}
                  >
                    {item.number || `INV-${item.id.slice(-6)}`}
                  </Text>
                  {item.client && (
                    <Text
                      style={[
                        styles.clientName,
                        { color: colors.fgMuted },
                      ]}
                    >
                      {item.client.name}
                    </Text>
                  )}
                </View>
                <Badge
                  label={invoiceStatusLabel(item)}
                  variant={getStatusVariant(item.status)}
                />
              </View>

              <View style={styles.invoiceDetails}>
                {item.issued_date && (
                  <View style={styles.detailRow}>
                    <Icon
                      name="calendar-outline"
                      size={16}
                      color={colors.fgMuted}
                    />
                    <Text
                      style={[
                        styles.detailText,
                        { color: colors.fgMuted },
                      ]}
                    >
                      Issued: {formatDate(item.issued_date)}
                    </Text>
                  </View>
                )}
                {item.due_date && (
                  <View style={styles.detailRow}>
                    <Icon
                      name="time-outline"
                      size={16}
                      color={colors.fgMuted}
                    />
                    <Text
                      style={[
                        styles.detailText,
                        { color: colors.fgMuted },
                      ]}
                    >
                      Due: {formatDate(item.due_date)}
                    </Text>
                  </View>
                )}
              </View>

              <View style={[styles.totalContainer, { borderTopColor: colors.line }]}>
                <Text
                  style={[styles.totalLabel, { color: colors.fgMuted }]}
                >
                  Total
                </Text>
                <View style={styles.totalRow}>
                  <Text
                    style={[styles.totalAmount, { color: colors.fg }]}
                    numberOfLines={1}
                    adjustsFontSizeToFit
                    minimumFontScale={0.7}
                  >
                    {formatCurrency(
                      parseFloat(item.total || "0"),
                      item.currency,
                    )}
                  </Text>
                  <Icon
                    name="chevron-forward"
                    size={20}
                    color={colors.fgMuted}
                  />
                </View>
              </View>
            </Card>
          </TouchableOpacity>
        )}
      />
      )}

      <FAB
        onPress={() => router.push("/invoices/create")}
        accessibilityLabel="Create invoice"
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  searchContainer: {
    paddingHorizontal: space['4'],
    paddingTop: space['4'],
    paddingBottom: space['3'],
  },
  filtersContainer: {
    paddingBottom: space['1'],
  },
  filtersList: {
    paddingHorizontal: space['4'],
  },
  listContent: {
    padding: space['4'],
    paddingTop: space['3'],
  },
  loadingFooter: {
    paddingVertical: space['4'],
  },
  invoiceCard: {
    marginBottom: space['3'],
    gap: space['3'],
  },
  invoiceHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "flex-start",
    gap: space['3'],
  },
  invoiceInfo: {
    flex: 1,
    gap: space['1'],
  },
  invoiceNumber: {
    ...type.h3,
    fontFamily: type.h1.fontFamily,
  },
  clientName: {
    ...type.body,
  },
  invoiceDetails: {
    gap: space['1'],
  },
  detailRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: space['2'],
  },
  detailText: {
    ...type.small,
  },
  totalContainer: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: space['2'],
    paddingTop: space['3'],
    borderTopWidth: 1,
  },
  totalLabel: {
    ...type.body,
  },
  totalRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: space['2'],
    flexShrink: 1,
  },
  totalAmount: {
    ...type.moneyLg,
    flexShrink: 1,
  },
});
