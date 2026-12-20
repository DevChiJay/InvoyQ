import React from "react";
import {
  TouchableOpacity,
  StyleSheet,
  View,
  ActivityIndicator,
} from "react-native";
import { Text } from "@/components/ui/Text";
import { Ionicons } from "@expo/vector-icons";
import { useGoogleAuth } from "@/hooks/useGoogleAuth";

interface GoogleSignInButtonProps {
  mode?: "login" | "register";
  onSuccess?: () => void;
  onError?: (error: unknown) => void;
}

export function GoogleSignInButton({
  mode = "login",
  onSuccess,
  onError,
}: GoogleSignInButtonProps) {
  const { signInWithGoogle, isLoading, isReady } = useGoogleAuth();

  // Builds without the Google client ids can't sign in, so don't offer a dead button.
  if (!isReady) return null;

  const handlePress = async () => {
    const result = await signInWithGoogle();

    if (result.success && onSuccess) {
      onSuccess();
    } else if (!result.success && result.error && onError) {
      onError(result.error);
    }
  };

  const buttonText =
    mode === "login" ? "Continue with Google" : "Sign up with Google";

  return (
    <TouchableOpacity
      style={[
        styles.button,
        {
          backgroundColor: "rgba(255, 255, 255, 0.95)",
          borderColor: "rgba(0, 0, 0, 0.1)",
        },
      ]}
      onPress={handlePress}
      disabled={isLoading}
      activeOpacity={0.7}
      accessibilityRole="button"
      accessibilityLabel={buttonText}
      accessibilityState={{ busy: isLoading, disabled: isLoading }}
    >
      {isLoading ? (
        <ActivityIndicator size="small" color="#4285F4" />
      ) : (
        <>
          <View style={styles.iconContainer}>
            <Ionicons name="logo-google" size={20} color="#4285F4" />
          </View>
          <Text style={[styles.buttonText, { color: "#1F2937" }]}>
            {buttonText}
          </Text>
        </>
      )}
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  button: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 14,
    paddingHorizontal: 20,
    borderRadius: 12,
    borderWidth: 1,
    marginVertical: 8,
    minHeight: 52,
  },
  iconContainer: {
    marginRight: 12,
  },
  buttonText: {
    fontSize: 16,
    fontWeight: "600",
  },
});
