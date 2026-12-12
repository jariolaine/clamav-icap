create or replace procedure render_icap_upload_errors (
  p_dynamic_action  in            apex_plugin.t_dynamic_action
, p_plugin          in            apex_plugin.t_plugin
, p_param           in            apex_plugin.t_dynamic_action_render_param
, p_result          in out nocopy apex_plugin.t_dynamic_action_render_result
)
as
  l_attribute varchar2(32767);
  l_message   varchar2(32767);
begin

  l_attribute :=
    p_plugin.attributes.get_varchar2( 'error-message' )
  ;

  l_message :=
    apex_lang.get_message( p_name => l_attribute )
  ;

  -- A missing Text Message is returned as an escaped, upper-case name.
  -- Preserve the original attribute text, including case and special characters.
  if l_message = apex_escape.html( upper( l_attribute ) )
  then
    l_message := l_attribute;
  end if;

  p_result.function_name := 'ICAP_UPLOAD_ERRORS.init';

  p_result.function_param.open_object;

  p_result.function_param.put(
    'message'
  , l_message
  );

  p_result.function_param.close_object;

end render_icap_upload_errors;
/
