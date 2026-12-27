import { useState } from "react";
import {
  ActivityIndicator,
  Alert,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Switch,
  View,
} from "react-native";
import { isAxiosError } from "axios";
import { Stack } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ErrorState } from "@/components/ui/ErrorState";
import { FormField } from "@/components/ui/FormField";
import { Icon } from "@/components/ui/Icon";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { Text } from "@/components/ui/Text";
import { radius, size, space, type } from "@/constants/theme";
import { useKeyboardOffset } from "@/hooks/useKeyboardOffset";
import {
  useBanks,
  useConnectPayouts,
  useDisconnectPayouts,
  usePayouts,
  useResolveAccount,
} from "@/hooks/usePayouts";
import { useTheme } from "@/hooks/useTheme";
import type { PayoutAccount, PayoutStatus } from "@/types/payouts";
import { showError, showSuccess } from "@/utils/alerts";

function errorText(error: unknown, fallback: string): string {
  if (!isAxiosError(error)) return fallback;
  if (!error.response) return "You seem to be offline. Check your connection, then try again.";
  if (error.response.status === 429) return "Too many tries. Wait a minute, then try again.";
  const detail = error.response.data?.detail;
  return typeof detail === "string" ? detail : fallback;
}

export default function GetPaidScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const keyboardOffset = useKeyboardOffset();
  const payouts = usePayouts();
  const [changing, setChanging] = useState(false);
  const status = payouts.data;
  const account = status?.account;
  const editing = changing || (!account && status?.status !== "pending");

  return (
    <KeyboardAvoidingView
      style={[styles.container, { backgroundColor: colors.canvas }]}
      behavior={Platform.OS === "ios" ? "padding" : "height"}
      keyboardVerticalOffset={keyboardOffset}
    >
      <Stack.Screen options={{ title: "Get paid" }} />
      <ScrollView
        contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + space["6"] }]}
        keyboardShouldPersistTaps="handled"
      >
        {payouts.isLoading ? (
          <ActivityIndicator size="large" color={colors.accentFg} style={styles.loading} />
        ) : !status ? (
          <ErrorState
            title="Your payout details didn't load"
            message="Check your connection and try again."
            onRetry={() => payouts.refetch()}
          />
        ) : !status.available ? (
          <Text style={[styles.body, { color: colors.fgMuted }]}>
            Online payments aren&apos;t available yet.
          </Text>
        ) : (
          <>
            <Text style={[styles.body, { color: colors.fgMuted }]}>
              Clients pay your invoices online and the money goes to this bank account.
            </Text>
            <RequestNotice status={status} />
            {editing ? (
              <ConnectForm
                onDone={() => setChanging(false)}
                onCancel={changing ? () => setChanging(false) : undefined}
              />
            ) : account ? (
              <Connected account={account} onChange={() => setChanging(true)} />
            ) : (
              <Button title="Change details" variant="outline" onPress={() => setChanging(true)} />
            )}
            <Fees status={status} />
          </>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

/** Details we already have: waiting for approval, or sent back with a reason. */
function RequestNotice({ status }: { status: PayoutStatus }) {
  const { colors } = useTheme();
  const { request, account } = status;
  if ((request?.status ?? status.status) === "needs_fixing") {
    return (
      <View
        style={[
          styles.box,
          styles.notice,
          { backgroundColor: colors.warningSoft, borderColor: colors.warningLine },
        ]}
      >
        <Icon name="warning" size={20} color={colors.warning} />
        <View style={styles.flex}>
          <Text style={[styles.label, { color: colors.warningFg }]}>
            Your bank details need fixing
          </Text>
          <Text style={[styles.body, { color: colors.warningFg }]}>{status.reason}</Text>
          {account && (
            <Text style={[styles.small, { color: colors.warningFg }]}>
              Payments keep going to your current account.
            </Text>
          )}
        </View>
      </View>
    );
  }
  if (!request) return null;
  return (
    <Card style={styles.group}>
      <Text style={[styles.label, { color: colors.fg }]}>
        {account
          ? "We're checking your new account. Payments go to your current one until it's ready."
          : "We're setting up your payouts. This usually takes one business day."}
      </Text>
      <Text style={[styles.body, { color: colors.fgMuted }]}>
        {request.account_name}, {request.bank_name}, account ending {request.account_last4}
      </Text>
    </Card>
  );
}

function Connected({ account, onChange }: { account: PayoutAccount; onChange: () => void }) {
  const { colors } = useTheme();
  const disconnect = useDisconnectPayouts();

  const confirmDisconnect = () =>
    Alert.alert(
      "Disconnect your account?",
      "Clients won't be able to pay from links you've already shared. To start again, you'll send your bank details for a new check.",
      [
        { text: "Keep it", style: "cancel" },
        {
          text: "Disconnect",
          style: "destructive",
          onPress: () =>
            disconnect.mutate(undefined, {
              onError: (error) =>
                showError(errorText(error, "Couldn't disconnect. Please try again.")),
            }),
        },
      ],
    );

  return (
    <Card style={styles.group}>
      <View>
        <Text style={[styles.heading, { color: colors.fg }]}>{account.account_name}</Text>
        <Text style={[styles.body, { color: colors.fgMuted }]}>
          {account.bank_name}, account ending {account.account_last4}
        </Text>
      </View>
      <View style={styles.inline}>
        <Icon name="checkmark-circle" size={20} color={colors.success} />
        <Text style={[styles.small, styles.flex, { color: colors.successFg }]}>
          Unpaid naira invoices have a pay link
        </Text>
      </View>
      <Button title="Change account" variant="outline" onPress={onChange} />
      <Button
        title="Disconnect"
        variant="ghost"
        onPress={confirmDisconnect}
        loading={disconnect.isPending}
      />
    </Card>
  );
}

function ConnectForm({ onDone, onCancel }: { onDone: () => void; onCancel?: () => void }) {
  const { colors } = useTheme();
  const banks = useBanks(true);
  const connect = useConnectPayouts();
  const [bankCode, setBankCode] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  // What the switch was turned on for: another account turns it off by itself.
  const [confirmedFor, setConfirmedFor] = useState<string | null>(null);
  const resolved = useResolveAccount(bankCode, accountNumber);
  // null: Paystack's lookup isn't working, so the name is typed and checked by a person
  const lookupDown = resolved.data === null && !resolved.isFetching;
  const [typedName, setTypedName] = useState("");
  const name = lookupDown ? typedName.trim() : resolved.data;
  const key = `${bankCode}:${accountNumber}:${name}`;
  const confirmed = Boolean(name) && confirmedFor === key;

  if (banks.isError && !banks.data) {
    return (
      <ErrorState
        title="The bank list didn't load"
        message="Check your connection and try again."
        onRetry={() => banks.refetch()}
      />
    );
  }

  const save = () => {
    if (!name || !confirmed) return;
    connect.mutate(
      { bank_code: bankCode, account_number: accountNumber, account_name: name },
      {
        onSuccess: (data) => {
          onDone();
          showSuccess(
            data.request ? "Details sent. We'll take it from here." : "You're set to get paid.",
          );
        },
        onError: (error) => {
          showError(errorText(error, "Your details couldn't be sent. Please try again."));
          // The name is different now
          if (isAxiosError(error) && error.response?.status === 409) void resolved.refetch();
        },
      },
    );
  };

  return (
    <Card>
      <FormField label="Bank">
        <Select
          value={bankCode}
          onChange={setBankCode}
          options={(banks.data ?? []).map((b) => ({ label: b.name, value: b.code }))}
          placeholder="Choose your bank"
          searchable
          searchPlaceholder="Search banks..."
          loading={banks.isLoading}
        />
      </FormField>
      <FormField
        label="Account number"
        error={
          resolved.isError && !resolved.isFetching
            ? errorText(resolved.error, "We couldn't check that account. Please try again.")
            : undefined
        }
      >
        <Input
          value={accountNumber}
          onChangeText={(text) => setAccountNumber(text.replace(/\D/g, "").slice(0, 10))}
          placeholder="10 digits"
          keyboardType="number-pad"
          autoComplete="off"
          maxLength={10}
          error={resolved.isError && !resolved.isFetching}
        />
      </FormField>

      {resolved.isFetching && (
        <View style={[styles.inline, styles.spaced]}>
          <ActivityIndicator color={colors.accentFg} />
          <Text style={[styles.small, { color: colors.fgMuted }]}>Checking the account name...</Text>
        </View>
      )}
      {lookupDown && (
        <FormField
          label="Account name"
          hint="We couldn't look the name up just now. Type it exactly as your bank has it."
        >
          <Input
            value={typedName}
            onChangeText={setTypedName}
            autoComplete="off"
            autoCapitalize="words"
            maxLength={200}
          />
        </FormField>
      )}
      {name && !resolved.isFetching && (
        <View style={[styles.group, styles.spaced]} accessibilityLiveRegion="polite">
          {!lookupDown && (
            <View
              style={[
                styles.box,
                { backgroundColor: colors.accentSoft, borderColor: colors.accent },
              ]}
            >
              <Text style={[styles.small, { color: colors.fgMuted }]}>Account name</Text>
              <Text style={[styles.name, { color: colors.fg }]}>{name}</Text>
            </View>
          )}
          <View
            style={[
              styles.box,
              styles.inline,
              { backgroundColor: colors.warningSoft, borderColor: colors.warningLine },
            ]}
          >
            <Icon name="warning" size={20} color={colors.warning} />
            <Text style={[styles.small, styles.flex, { color: colors.warningFg }]}>
              Check these details carefully. Money sent to a wrong account can&apos;t be recovered by
              Paystack or InvoyQ.
            </Text>
          </View>
          <View style={[styles.inline, styles.confirm]}>
            <Text style={[styles.label, styles.flex, { color: colors.fg }]}>
              Yes, this is my account
            </Text>
            <Switch
              value={confirmed}
              onValueChange={(on) => setConfirmedFor(on ? key : null)}
              trackColor={{ true: colors.accent, false: colors.lineStrong }}
              accessibilityLabel="Yes, this is my account"
              style={styles.switch}
            />
          </View>
        </View>
      )}

      <View style={styles.group}>
        <Button
          title="Send details"
          onPress={save}
          disabled={!confirmed}
          loading={connect.isPending}
        />
        {onCancel && <Button title="Cancel" variant="ghost" onPress={onCancel} />}
      </View>
    </Card>
  );
}

/** States the fees and nothing about plans: the apps must not mention upgrades. */
function Fees({ status }: { status: PayoutStatus }) {
  const { colors } = useTheme();
  const none = Number(status.fee_percent) === 0;
  return (
    <Card style={styles.group}>
      <Text style={[styles.heading, { color: colors.fg }]} accessibilityRole="header">
        What each payment costs you
      </Text>
      <Text style={[styles.body, { color: colors.fgMuted }]}>
        {none
          ? "InvoyQ fee: none."
          : `InvoyQ fee: ${status.fee_percent}%, never more than ₦${Number(status.fee_cap).toLocaleString("en-US")} per payment.`}
      </Text>
      <Text style={[styles.body, { color: colors.fgMuted }]}>{status.paystack_fee_text}</Text>
      <Text style={[styles.body, { color: colors.fgMuted }]}>
        Both are taken from the payment. Paystack sends the rest straight to your bank; InvoyQ never
        holds your money.
      </Text>
    </Card>
  );
}

const styles = StyleSheet.create({
  // iOS switches default to the top of the row
  switch: { alignSelf: "center" },
  container: { flex: 1 },
  content: { padding: space["4"], gap: space["4"] },
  loading: { marginTop: space["10"] },
  group: { gap: space["3"] },
  inline: { flexDirection: "row", alignItems: "center", gap: space["2"] },
  spaced: { marginBottom: space["4"] },
  flex: { flex: 1 },
  box: { borderWidth: 1, borderRadius: radius.md, padding: space["3"] },
  notice: { flexDirection: "row", gap: space["2"] },
  confirm: { minHeight: size.tapMin },
  heading: { ...type.h3 },
  name: { ...type.h2 },
  label: { ...type.label },
  body: { ...type.body },
  small: { ...type.small },
});
