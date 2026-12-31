            ):

                st.error(
                    "Fill in every field. The reason must contain "
                    "at least 10 characters."
                )

            else:

                with st.spinner("Releasing payment hold..."):

                    try:

                        release_payment_hold(
                            app_id,
                            {
                                "released_by": released_by.strip(),
                                "reason": reason.strip(),
                                "verification_method": method,
                                "evidence_reference": reference.strip()
                            }
                        )

                        st.session_state["release_message"] = (
                            "Payment hold released successfully."
                        )

                        st.rerun()

                    except (
                        requests.RequestException,
                        RuntimeError
                    ) as e:

                        st.error(
                            f"Payment hold release failed: {e}"
                        )

                    except Exception as e:

                        st.error(
                            f"Unexpected payment release error: {e}"
                        )
