import React, { useState, useEffect, useMemo } from "react";
import {
  View,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  ActivityIndicator,
  Switch,
  KeyboardAvoidingView,
  Platform,
} from "react-native";
import { Text } from "@/components/ui/Text";
import { Stack, router, useLocalSearchParams } from "expo-router";
import { Icon } from "@/components/ui/Icon";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useTheme } from "@/hooks/useTheme";
import { useProduct, useUpdateProduct, useProducts } from "@/hooks/useProducts";
import {
  FormField,
  Input,
  TextArea,
  NumberInput,
  Select,
  Button,
  SelectOption,
} from "@/components/ui";
import {
  validateForm,
  hasErrors,
  sanitizeFormData,
  getFieldError,
} from "@/utils/formHelpers";
import { showError } from "@/utils/alerts";
import { z } from "zod";
import { useKeyboardOffset } from '@/hooks/useKeyboardOffset';

const productSchema = z.object({
  sku: z.string().min(1, "SKU is required"),
  name: z.string().min(1, "Name is required"),
  description: z.string().optional(),
  category: z.string().optional(),
  unit_price: z.string().min(1, "Unit price is required"),
  tax_rate: z.string().optional(),
  quantity_available: z.string().optional(),
  currency: z.string().min(1, "Currency is required"),
  is_active: z.boolean().optional(),
});

const currencyOptions: SelectOption[] = [
  { label: "NGN - Nigerian Naira", value: "NGN" },
  { label: "USD - US Dollar", value: "USD" },
  { label: "EUR - Euro", value: "EUR" },
  { label: "GBP - British Pound", value: "GBP" },
];

export default function EditProductScreen() {
  const keyboardOffset = useKeyboardOffset();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data: product, isLoading } = useProduct(id);
  const updateProduct = useUpdateProduct();
  const { data: productsData } = useProducts();

  // Get existing categories
  const existingCategories = useMemo(() => {
    const products = productsData?.pages?.flatMap((page) => page.items) || [];
    const categorySet = new Set<string>();
    products.forEach((p) => {
      if (p.category && p.category.trim()) {
        categorySet.add(p.category);
      }
    });
    return Array.from(categorySet).sort();
  }, [productsData]);

  const categoryOptions: SelectOption[] = [
    { label: "+ Select or Enter new category", value: "__custom__" },
    ...existingCategories.map((cat) => ({ label: cat, value: cat })),
  ];

  const [formData, setFormData] = useState({
    sku: "",
    name: "",
    description: "",
    category: "",
    unit_price: "",
    tax_rate: "",
    quantity_available: "",
    currency: "NGN",
    is_active: true,
  });

  const [categoryMode, setCategoryMode] = useState<"existing" | "custom">(
    "custom",
  );
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (product) {
      setFormData({
        sku: product.sku || "",
        name: product.name || "",
        description: product.description || "",
        category: product.category || "",
        unit_price: product.unit_price || "",
        tax_rate: product.tax_rate || "",
        quantity_available: product.quantity_available?.toString() || "0",
        currency: product.currency || "NGN",
        is_active: product.is_active,
      });
      // Set category mode based on whether the product's category exists in the list
      if (product.category && existingCategories.includes(product.category)) {
        setCategoryMode("existing");
      } else if (product.category) {
        setCategoryMode("custom");
      }
    }
  }, [product, existingCategories]);

  const handleChange = (field: string, value: string | boolean) => {
    setFormData((prev) => ({ ...prev, [field]: value }));
    if (errors[field]) {
      setErrors((prev) => {
        const newErrors = { ...prev };
        delete newErrors[field];
        return newErrors;
      });
    }
  };

  const handleSubmit = async () => {
    const validationErrors = validateForm(productSchema, formData);
    if (hasErrors(validationErrors)) {
      setErrors(validationErrors);
      return;
    }

    try {
      const sanitized = sanitizeFormData(formData);
      const apiData = {
        sku: sanitized.sku,
        name: sanitized.name,
        description: sanitized.description || undefined,
        category: sanitized.category || undefined,
        unit_price: parseFloat(sanitized.unit_price || "0"),
        tax_rate: sanitized.tax_rate
          ? parseFloat(sanitized.tax_rate)
          : undefined,
        quantity_available: sanitized.quantity_available
          ? parseInt(sanitized.quantity_available, 10)
          : undefined,
        currency: sanitized.currency,
        is_active: formData.is_active,
      };

      await updateProduct.mutateAsync({ id, data: apiData });
      router.back();
    } catch (error: any) {
      showError(error.response?.data?.detail || "Failed to update product");
    }
  };

  if (isLoading) {
    return (
      <View
        style={[
          styles.container,
          styles.centered,
          { backgroundColor: colors.background },
        ]}
      >
        <ActivityIndicator size="large" color={colors.primaryText} />
      </View>
    );
  }

  if (!product) {
    return (
      <View
        style={[
          styles.container,
          styles.centered,
          { backgroundColor: colors.background },
        ]}
      >
        <Text style={[styles.errorText, { color: colors.textSecondary }]}>
          Product not found
        </Text>
      </View>
    );
  }

  return (
    <View style={[styles.container, { backgroundColor: colors.background }]}>
      <Stack.Screen
        options={{
          title: "Edit Product",
          headerStyle: { backgroundColor: colors.surface },
          headerTintColor: colors.text,
          headerLeft: () => (
            <TouchableOpacity
              onPress={() => router.back()}
              style={styles.headerButton}
            >
              <Icon name="close" size={24} color={colors.text} />
            </TouchableOpacity>
          ),
        }}
      />

      <KeyboardAvoidingView
        style={styles.keyboardView}
        behavior={Platform.OS === "ios" ? "padding" : "height"}
        keyboardVerticalOffset={keyboardOffset}
      >
        <ScrollView
          style={styles.content}
          contentContainerStyle={styles.scrollContent}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
        >
          <FormField label="SKU" required error={getFieldError(errors, "sku")}>
            <Input
              value={formData.sku}
              onChangeText={(value) => handleChange("sku", value)}
              placeholder="e.g. PROD-001"
              error={!!errors.sku}
              autoCapitalize="characters"
            />
          </FormField>

          <FormField
            label="Product Name"
            required
            error={getFieldError(errors, "name")}
          >
            <Input
              value={formData.name}
              onChangeText={(value) => handleChange("name", value)}
              placeholder="Enter product name"
              error={!!errors.name}
              autoCapitalize="words"
            />
          </FormField>

          <FormField
            label="Description"
            error={getFieldError(errors, "description")}
          >
            <TextArea
              value={formData.description}
              onChangeText={(value) => handleChange("description", value)}
              placeholder="Enter product description"
              error={!!errors.description}
              numberOfLines={3}
            />
          </FormField>

          <FormField label="Category" error={getFieldError(errors, "category")}>
            {existingCategories.length > 0 ? (
              <>
                <Select
                  value={
                    categoryMode === "existing"
                      ? formData.category
                      : "__custom__"
                  }
                  onChange={(value) => {
                    if (value === "__custom__") {
                      setCategoryMode("custom");
                      handleChange("category", "");
                    } else {
                      setCategoryMode("existing");
                      handleChange("category", value);
                    }
                  }}
                  options={categoryOptions}
                  placeholder="Select or enter new"
                  error={!!errors.category}
                />
                {categoryMode === "custom" && (
                  <View style={{ marginTop: 8 }}>
                    <Input
                      value={formData.category}
                      onChangeText={(value) => handleChange("category", value)}
                      placeholder="Enter new category"
                      error={!!errors.category}
                      autoCapitalize="words"
                    />
                  </View>
                )}
              </>
            ) : (
              <Input
                value={formData.category}
                onChangeText={(value) => handleChange("category", value)}
                placeholder="e.g. Electronics, Furniture"
                error={!!errors.category}
                autoCapitalize="words"
              />
            )}
          </FormField>

          <FormField
            label="Currency"
            required
            error={getFieldError(errors, "currency")}
          >
            <Select
              value={formData.currency}
              onChange={(value) => handleChange("currency", value)}
              options={currencyOptions}
              placeholder="Select currency"
              error={!!errors.currency}
            />
          </FormField>

          <FormField
            label="Unit Price"
            required
            error={getFieldError(errors, "unit_price")}
          >
            <NumberInput
              value={formData.unit_price}
              onChangeValue={(value) => handleChange("unit_price", value)}
              placeholder="0.00"
              error={!!errors.unit_price}
              decimals={2}
              min={0}
            />
          </FormField>

          <FormField
            label="Tax Rate (%)"
            error={getFieldError(errors, "tax_rate")}
          >
            <NumberInput
              value={formData.tax_rate}
              onChangeValue={(value) => handleChange("tax_rate", value)}
              placeholder="0"
              error={!!errors.tax_rate}
              decimals={2}
              min={0}
              max={100}
            />
          </FormField>

          <FormField
            label="Stock Quantity Available"
            error={getFieldError(errors, "quantity_available")}
          >
            <NumberInput
              value={formData.quantity_available}
              onChangeValue={(value) =>
                handleChange("quantity_available", value)
              }
              placeholder="0"
              error={!!errors.quantity_available}
              decimals={0}
              min={0}
            />
          </FormField>

          <View style={styles.infoBox}>
            <Icon
              name="information-circle-outline"
              size={20}
              color={colors.primaryText}
            />
            <Text style={[styles.infoText, { color: colors.textSecondary }]}>
              Stock quantity can be set here or adjusted using +/- buttons from
              the product detail screen
            </Text>
          </View>

          <View style={styles.switchRow}>
            <View style={styles.switchLabel}>
              <Text style={[styles.label, { color: colors.text }]}>Active</Text>
              <Text
                style={[styles.switchHint, { color: colors.textSecondary }]}
              >
                Product is available for sale
              </Text>
            </View>
            <Switch
              value={formData.is_active}
              onValueChange={(value) => handleChange("is_active", value)}
              trackColor={{ false: colors.border, true: colors.primary }}
              thumbColor="#fff"
            />
          </View>
        </ScrollView>
      </KeyboardAvoidingView>

      <View
        style={[
          styles.footer,
          {
            borderTopColor: colors.border,
            paddingBottom: Math.max(insets.bottom, 16),
          },
        ]}
      >
        <Button
          title="Cancel"
          onPress={() => router.back()}
          variant="outline"
          style={styles.button}
        />
        <Button
          title={updateProduct.isPending ? "Saving..." : "Save Changes"}
          onPress={handleSubmit}
          variant="primary"
          disabled={updateProduct.isPending}
          style={styles.button}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  centered: {
    justifyContent: "center",
    alignItems: "center",
  },
  headerButton: {
    padding: 8,
  },
  keyboardView: {
    flex: 1,
  },
  content: {
    flex: 1,
  },
  scrollContent: {
    padding: 16,
    paddingBottom: 100,
  },
  infoBox: {
    flexDirection: "row",
    gap: 8,
    padding: 12,
    borderRadius: 8,
    backgroundColor: "rgba(0, 122, 255, 0.1)",
    marginBottom: 16,
  },
  infoText: {
    flex: 1,
    fontSize: 14,
  },
  switchRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 12,
    marginBottom: 16,
  },
  switchLabel: {
    flex: 1,
  },
  label: {
    fontSize: 14,
    fontWeight: "600",
    marginBottom: 4,
  },
  switchHint: {
    fontSize: 12,
  },
  footer: {
    flexDirection: "row",
    paddingHorizontal: 16,
    paddingTop: 16,
    gap: 12,
    borderTopWidth: 1,
  },
  button: {
    flex: 1,
  },
  errorText: {
    fontSize: 16,
  },
});
