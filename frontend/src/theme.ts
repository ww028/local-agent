import type { ThemeConfig } from "antd";

/**
 * Shared antd theme.
 *
 * The workbench is a dense, single-user local tool: flat surfaces, thin borders,
 * no floating cards and no rounded "dashboard" look. Tokens keep antd close to the
 * existing visual language instead of letting it impose its default spacing.
 */
export const workbenchTheme: ThemeConfig = {
  token: {
    colorPrimary: "#2d54d0",
    colorInfo: "#2d54d0",
    colorSuccess: "#138451",
    colorWarning: "#a05a00",
    colorError: "#b13434",
    colorText: "#172033",
    colorTextSecondary: "#5b667a",
    colorTextTertiary: "#7d899f",
    colorBgLayout: "#f4f6fa",
    colorBgContainer: "#ffffff",
    colorBorder: "#d7deea",
    colorBorderSecondary: "#e7ebf2",
    borderRadius: 8,
    borderRadiusSM: 6,
    borderRadiusLG: 10,
    controlHeight: 32,
    controlHeightSM: 26,
    fontSize: 13,
    fontFamily:
      '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
    boxShadow: "0 4px 16px rgba(23, 32, 51, 0.08)",
    boxShadowSecondary: "0 4px 16px rgba(23, 32, 51, 0.08)",
    wireframe: false,
  },
  components: {
    Button: {
      defaultShadow: "none",
      primaryShadow: "none",
      dangerShadow: "none",
      fontWeight: 500,
    },
    Card: { paddingLG: 16, borderRadiusLG: 10 },
    Menu: {
      itemHeight: 34,
      itemMarginInline: 0,
      itemMarginBlock: 1,
      itemBorderRadius: 8,
      itemSelectedBg: "#eef1f7",
      itemSelectedColor: "#1f2b3f",
      itemColor: "#3d4759",
      subMenuItemBg: "transparent",
      iconSize: 15,
    },
    Table: {
      headerBg: "#f5f7fa",
      headerColor: "#526169",
      headerSplitColor: "transparent",
      cellPaddingBlockSM: 5,
      cellPaddingInlineSM: 8,
      borderColor: "#e7ebf2",
      rowHoverBg: "#f7f9fd",
    },
    Tabs: { horizontalItemPadding: "6px 0", titleFontSize: 13 },
    Collapse: { headerPadding: "6px 0", contentPadding: "0 0 8px" },
    Descriptions: { itemPaddingBottom: 4 },
    Tag: { defaultBg: "#f2f4f8", defaultColor: "#526169" },
    Alert: { borderRadiusLG: 8, defaultPadding: "6px 12px" },
    Steps: { dotSize: 8, iconSize: 24 },
    Select: { optionPadding: "4px 10px" },
    Modal: { headerBg: "#ffffff", contentBg: "#ffffff" },
  },
};
